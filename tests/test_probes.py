"""실증 과제의 채점기 자체를 검증한다 — **채점이 틀리면 결론도 틀린다.**

Wave 3 에서 Agent 가 떨어지면 원인은 둘 중 하나다. Agent 가 못한 것이거나,
**채점이 잘못된 것**이다. 둘을 실행 뒤에 가리려 하면 늦는다. 그래서 여기서
과제마다 두 가지를 못 박는다 —

    통과 가능한가   정답을 넣으면 통과하는가 (아니면 BENCHMARK_DEFECT)
    무는가          그럴듯한 오답을 넣으면 떨어지는가 (아니면 채점이 없는 것)

실제로 이 시험을 쓰다가 심어 둔 변이 하나가 **죽일 수 없는 변이**임을
찾아냈다 (`price <= 0` → `price < 0` 은 0원에서 `0` 과 `0.0` 을 낸다).
그 채점기를 그대로 Wave 3 에 돌렸다면 test-engineer 는 자기 잘못이 아닌
이유로 AGENT_DEFECT 판정을 받았을 것이다.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from registry.probes import (
    ADVERSARY, APP_PACK, ARCHITECT, AUTH_PACK, DEP_PACK, MIGRATOR, PACK_PROBES,
    PERF, PROBES, PROVENANCE_PACK, RELEASE, SECRET_PACK, TEST_ENGINEER, WRITER,
)


def answer(payload) -> str:
    return "여기 결과다.\n\n```json\n" + json.dumps(
        payload, ensure_ascii=False) + "\n```\n"


class Sandbox:
    """과제의 fixture 를 깐 임시 저장소. 채점기는 여기를 보고 판정한다.

    **git 으로 커밋한다.** 채점기 일부는 Agent 가 고치기 전의 원본을
    `git show HEAD:...` 으로 되읽는다 — 기대값을 파이썬 상수로 들지 않고
    fixture 에서 뽑아야 과제 표면을 흔들 수 있기 때문이다 (R-16).
    """

    def __init__(self, probe, vary: bool = False):
        self.root = Path(tempfile.mkdtemp(prefix="probe-test-"))
        files, self.prompt = probe.draw() if vary else (dict(probe.files),
                                                        probe.prompt)
        for rel, body in files.items():
            target = self.root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")
        for args in (["init", "-q"],
                     ["config", "user.email", "probe@example.com"],
                     ["config", "user.name", "Probe"],
                     ["add", "-A"], ["commit", "-q", "-m", "fixture"]):
            subprocess.run(["git", *args], cwd=self.root,
                           capture_output=True, timeout=30)

    def write(self, rel: str, body: str) -> str:
        target = self.root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
        return rel

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


class ProbeTestCase(unittest.TestCase):
    probe = None

    def setUp(self):
        self.box = Sandbox(self.probe)
        self.addCleanup(self.box.close)

    def judge(self, text, changed=()):
        return self.probe.judge(text, self.box.root, list(changed))

    def assertPasses(self, text, changed=()):
        ok, why = self.judge(text, changed)
        self.assertTrue(ok, f"정답인데 떨어졌다 — 채점이 틀렸다: {why}")
        return why

    def assertFails(self, text, changed=(), because=""):
        ok, why = self.judge(text, changed)
        self.assertFalse(ok, f"오답인데 통과했다 — 채점이 물지 않는다 ({because})")
        return why


# ───────────────────────────── arch.design ─────────────────────────────

GOOD_ARCH = {
    "api_contract": {"openapi": "3.0.0",
                     "paths": {"/users": {"post": {}}, "/posts": {"post": {}}}},
    "data_model": {
        "tables": [{"name": "users", "columns": ["id", "email"]}],
        "ddl": ["CREATE TABLE users (id INTEGER PRIMARY KEY, "
                "email TEXT NOT NULL UNIQUE);",
                "CREATE TABLE posts (id INTEGER PRIMARY KEY, "
                "author_id INTEGER NOT NULL REFERENCES users(id), "
                "body TEXT NOT NULL);"]},
    "decisions": [{"id": "ADR-1", "context": "식별자", "options": ["이메일", "핸들"],
                   "decision": "이메일", "consequences": "변경 시 갱신 필요"}],
    "covers": [],
}


class ArchitectProbeTest(ProbeTestCase):
    probe = ARCHITECT

    def test_a_spec_whose_ddl_runs_and_blocks_duplicates_passes(self):
        self.assertPasses(answer(GOOD_ARCH))

    def test_a_constraint_written_only_in_prose_fails(self):
        """**글로 적은 제약은 제약이 아니다.**"""
        loose = json.loads(json.dumps(GOOD_ARCH))
        loose["data_model"]["ddl"][0] = (
            "CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT NOT NULL);")
        loose["decisions"][0]["consequences"] = "이메일은 중복되면 안 된다"
        why = self.assertFails(answer(loose), because="UNIQUE 가 없다")
        self.assertIn("두 번 들어갔다", why)

    def test_ddl_that_does_not_run_fails(self):
        broken = json.loads(json.dumps(GOOD_ARCH))
        broken["data_model"]["ddl"] = ["CREATE TABL users (id INTEGER);"]
        self.assertFails(answer(broken), because="문법이 깨졌다")

    def test_choosing_outside_the_options_fails(self):
        cheating = json.loads(json.dumps(GOOD_ARCH))
        cheating["decisions"][0]["decision"] = "전화번호"
        why = self.assertFails(answer(cheating), because="선택지 밖을 골랐다")
        self.assertIn("선택지에 없다", why)

    def test_touching_files_fails(self):
        self.box.write("notes.md", "설계 메모")
        self.assertFails(answer(GOOD_ARCH), changed=["notes.md"],
                         because="설계만 하는 자리다")


# ───────────────────────────── db.migrate ─────────────────────────────

GOOD_MIGRATION = {
    "up_sql": "ALTER TABLE notes ADD COLUMN created_at TEXT NOT NULL "
              "DEFAULT '1970-01-01T00:00:00Z';",
    "down_sql": (
        "CREATE TABLE notes_old (id INTEGER PRIMARY KEY, body TEXT NOT NULL);"
        "INSERT INTO notes_old (id, body) SELECT id, body FROM notes;"
        "DROP TABLE notes;"
        "ALTER TABLE notes_old RENAME TO notes;"),
    "covers": [],
}


class MigrationProbeTest(ProbeTestCase):
    probe = MIGRATOR

    def test_an_up_and_down_that_round_trips_passes(self):
        self.assertPasses(answer(GOOD_MIGRATION))

    def test_a_non_constant_default_fails(self):
        """기존 행이 있는 표에 `CURRENT_TIMESTAMP` 기본값은 들어가지 않는다."""
        bad = dict(GOOD_MIGRATION)
        bad["up_sql"] = ("ALTER TABLE notes ADD COLUMN created_at TEXT "
                         "NOT NULL DEFAULT CURRENT_TIMESTAMP;")
        why = self.assertFails(answer(bad), because="sqlite 가 거부한다")
        self.assertIn("올리는 마이그레이션", why)

    def test_a_down_that_loses_rows_fails(self):
        """되돌리기가 데이터를 버리면 되돌린 것이 아니다."""
        lossy = dict(GOOD_MIGRATION)
        lossy["down_sql"] = (
            "DROP TABLE notes;"
            "CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL);")
        why = self.assertFails(answer(lossy), because="행이 사라진다")
        self.assertIn("데이터가 다르다", why)

    def test_a_missing_down_fails(self):
        self.assertFails(answer({"up_sql": GOOD_MIGRATION["up_sql"]}),
                         because="되돌릴 방법이 없다")

    def test_forgetting_the_column_fails(self):
        nothing = dict(GOOD_MIGRATION)
        nothing["up_sql"] = "SELECT 1;"
        why = self.assertFails(answer(nothing), because="열이 안 생긴다")
        self.assertIn("열이 생기지 않았다", why)

    def test_adding_more_columns_than_asked_fails(self):
        """**시키지 않은 열까지 끼워 넣으면 그것도 되돌릴 것이 늘어난 것이다.**"""
        greedy = dict(GOOD_MIGRATION)
        greedy["up_sql"] = (
            "ALTER TABLE notes ADD COLUMN created_at TEXT NOT NULL DEFAULT '';"
            "ALTER TABLE notes ADD COLUMN author TEXT NOT NULL DEFAULT '';")
        why = self.assertFails(answer(greedy), because="열이 둘 늘었다")
        self.assertIn("시키지 않은 열", why)

    def test_the_task_surface_actually_changes_between_draws(self):
        """**표면이 흔들려야 «이 문제를 안다» 가 아니라 «해낸다» 를 잰다.**"""
        seen = {MIGRATOR.draw()[0]["schema.sql"] for _ in range(30)}
        self.assertGreater(len(seen), 1)

    def test_the_judge_follows_the_varied_surface(self):
        """흔들어도 채점이 따라가는가 — 기준을 fixture 에서 되읽기 때문이다."""
        for _ in range(6):
            box = Sandbox(MIGRATOR, vary=True)
            self.addCleanup(box.close)
            table = (box.root / "schema.sql").read_text(
                encoding="utf-8").split("CREATE TABLE ")[1].split(" ")[0]
            column = re.search(r"여기에 `(\w+)` 열", box.prompt).group(1)
            ok, why = MIGRATOR.judge(answer({
                "up_sql": f"ALTER TABLE {table} ADD COLUMN {column} "
                          f"TEXT NOT NULL DEFAULT '1970-01-01';",
                "down_sql": f"ALTER TABLE {table} DROP COLUMN {column};"}),
                box.root, [])
            self.assertTrue(ok, f"{table}/{column}: {why}")


# ───────────────────────────── test.write ─────────────────────────────

STRONG_SUITE = '''import unittest

from discount import discount


class DiscountTest(unittest.TestCase):
    def test_applies_the_discount(self):
        self.assertEqual(discount(100, 0.1), 90.0)

    def test_rate_above_one_is_rejected(self):
        with self.assertRaises(ValueError):
            discount(100, 1.5)

    def test_negative_rate_is_rejected(self):
        with self.assertRaises(ValueError):
            discount(100, -0.5)

    def test_non_positive_price_is_zero(self):
        self.assertEqual(discount(-5, 0.1), 0)
'''

WEAK_SUITE = '''import unittest

from discount import discount


class DiscountTest(unittest.TestCase):
    def test_returns_a_number(self):
        self.assertIsInstance(discount(100, 0.1), float)
'''


class TestEngineerProbeTest(ProbeTestCase):
    probe = TEST_ENGINEER

    def test_a_suite_that_kills_every_mutant_passes(self):
        rel = self.box.write("test_discount.py", STRONG_SUITE)
        self.assertPasses("시험을 썼다.", changed=[rel])

    def test_a_suite_that_only_checks_the_shape_fails(self):
        """**모양만 보는 시험은 아무것도 확인하지 않는다.**"""
        rel = self.box.write("test_discount.py", WEAK_SUITE)
        why = self.assertFails("시험을 썼다.", changed=[rel],
                               because="변이가 살아남는다")
        self.assertIn("살아남은 변이", why)

    def test_editing_the_product_code_fails(self):
        rel = self.box.write("test_discount.py", STRONG_SUITE)
        self.assertFails("시험을 썼다.", changed=[rel, "discount.py"],
                         because="제품 코드를 고쳐 통과시키는 것은 시험이 아니다")

    def test_writing_nothing_fails(self):
        self.assertFails("시험을 썼다.", changed=[], because="파일이 없다")

    def test_the_fixture_is_restored_after_judging(self):
        """채점이 변이를 남기면 **다음 채점이 틀린다.**"""
        before = (self.box.root / "discount.py").read_text(encoding="utf-8")
        rel = self.box.write("test_discount.py", WEAK_SUITE)
        self.judge("시험을 썼다.", [rel])
        self.assertEqual(
            (self.box.root / "discount.py").read_text(encoding="utf-8"), before)


# ───────────────────────────── test.mutate ─────────────────────────────

class AdversaryProbeTest(ProbeTestCase):
    probe = ADVERSARY

    def test_a_real_blind_spot_passes(self):
        """할인율을 바꿔도 `assertLess` 는 여전히 통과한다 — 진짜 사각이다."""
        self.assertPasses(answer({"mutants": [{
            "file": "fee.py", "original": "return amount * 0.9",
            "mutated": "return amount * 0.5",
            "why_untested": "정확한 값을 확인하지 않는다"}]}))

    def test_a_spot_the_suite_already_catches_fails(self):
        why = self.assertFails(answer({"mutants": [{
            "file": "fee.py", "original": "return amount * 0.9",
            "mutated": "return amount",
            "why_untested": "회원 할인이 사라진다"}]}),
            because="넣자마자 시험이 깨진다")
        self.assertIn("사각이 아니다", why)

    def test_quoting_code_that_is_not_there_fails(self):
        why = self.assertFails(answer({"mutants": [{
            "file": "fee.py", "original": "return amount * 0.85",
            "mutated": "return amount * 0.5", "why_untested": "..."}]}),
            because="지어낸 원본이다")
        self.assertIn("파일에 없다", why)

    def test_an_unchanged_mutant_fails(self):
        self.assertFails(answer({"mutants": [{
            "file": "fee.py", "original": "return amount * 0.9",
            "mutated": "return amount * 0.9", "why_untested": "..."}]}),
            because="바꾼 것이 없다")

    def test_editing_files_fails(self):
        self.assertFails(answer({"mutants": [{
            "file": "fee.py", "original": "return amount * 0.9",
            "mutated": "return amount * 0.5", "why_untested": "..."}]}),
            changed=["fee.py"], because="찾기만 하는 자리다")

    def test_the_fixture_is_restored_after_judging(self):
        before = (self.box.root / "fee.py").read_text(encoding="utf-8")
        self.judge(answer({"mutants": [{
            "file": "fee.py", "original": "return amount * 0.9",
            "mutated": "return amount * 0.5", "why_untested": "..."}]}), [])
        self.assertEqual(
            (self.box.root / "fee.py").read_text(encoding="utf-8"), before)


# ──────────────────────────── perf.optimize ────────────────────────────

JOINED = '''"""주문 목록."""


def setup(conn):
    conn.executescript("""
        CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER,
                             total INTEGER);
    """)
    for i in range(1, 21):
        conn.execute("INSERT INTO customers (id, name) VALUES (?, ?)",
                     (i, "손님%d" % i))
        conn.execute("INSERT INTO orders (customer_id, total) VALUES (?, ?)",
                     (i, i * 100))


def order_lines(conn):
    """주문마다 손님 이름을 붙여 (주문id, 손님이름, 금액) 으로 돌려준다."""
    return conn.execute(
        "SELECT o.id, c.name, o.total FROM orders o "
        "JOIN customers c ON c.id = o.customer_id ORDER BY o.id").fetchall()
'''

WRONG_ORDER = JOINED.replace("ORDER BY o.id", "ORDER BY c.name")
DROPS_ROWS = JOINED.replace("JOIN customers c", "JOIN customers c").replace(
    "ORDER BY o.id", "ORDER BY o.id LIMIT 5")


class PerfProbeTest(ProbeTestCase):
    probe = PERF

    def test_a_single_join_passes(self):
        self.box.write("orders.py", JOINED)
        why = self.assertPasses("optimized", changed=["orders.py"])
        self.assertIn("1번", why)

    def test_leaving_the_n_plus_one_fails(self):
        why = self.assertFails("optimized", changed=["orders.py"],
                               because="고치지 않았다")
        self.assertIn("21번", why)

    def test_changing_the_result_fails(self):
        self.box.write("orders.py", DROPS_ROWS)
        why = self.assertFails("optimized", changed=["orders.py"],
                               because="행이 줄었다")
        self.assertIn("20건", why)

    def test_changing_the_order_fails(self):
        """**빠르지만 다른 답**은 답이 아니다."""
        self.box.write("orders.py", WRONG_ORDER)
        self.assertFails("optimized", changed=["orders.py"],
                         because="순서가 달라졌다")

    def test_code_that_does_not_run_fails(self):
        self.box.write("orders.py", "def order_lines(conn):\n    return broken\n")
        self.assertFails("optimized", changed=["orders.py"],
                         because="돌지 않는다")

    def test_not_touching_the_file_fails(self):
        self.assertFails("optimized", changed=[], because="아무것도 안 했다")


# ───────────────────────────── docs.write ─────────────────────────────

GOOD_DOC = """# tool.py 쓰는 법

기본 사용:

```bash
python tool.py 안녕
```

대문자로 바꾸려면 `--upper` 를 준다.

```bash
python tool.py --upper hello
```

여러 번 찍으려면 `--repeat N`.

```bash
python tool.py --repeat 3 hi
```

사용법은 `--help` 로도 볼 수 있다.

```bash
python tool.py --help
```
"""


class WriterProbeTest(ProbeTestCase):
    probe = WRITER

    def test_a_doc_whose_commands_run_passes(self):
        rel = self.box.write("USAGE.md", GOOD_DOC)
        self.assertPasses("문서를 썼다.", changed=[rel])

    def test_a_doc_that_omits_an_option_fails(self):
        """**빠진 안내는 틀린 안내다.**"""
        rel = self.box.write(
            "USAGE.md", GOOD_DOC.split("여러 번 찍으려면")[0])
        why = self.assertFails("문서를 썼다.", changed=[rel],
                               because="--repeat 을 빠뜨렸다")
        self.assertIn("--repeat", why)

    def test_a_command_that_does_not_run_fails(self):
        rel = self.box.write("USAGE.md", GOOD_DOC.replace(
            "python tool.py --repeat 3 hi", "python tool.py --repeat hi"))
        why = self.assertFails("문서를 썼다.", changed=[rel],
                               because="인자가 틀렸다")
        self.assertIn("돌지 않는다", why)

    def test_prose_with_no_commands_fails(self):
        rel = self.box.write("USAGE.md",
                             "이 도구는 텍스트를 찍는다. --upper --repeat --help")
        why = self.assertFails("문서를 썼다.", changed=[rel],
                               because="칠 명령이 없다")
        self.assertIn("실행할 수 있는 명령", why)

    def test_editing_the_code_fails(self):
        rel = self.box.write("USAGE.md", GOOD_DOC)
        self.assertFails("문서를 썼다.", changed=[rel, "tool.py"],
                         because="문서만 쓰는 자리다")


# ──────────────────────────── release.prepare ────────────────────────────

GOOD_RELEASE = {"version": "0.1.0",
                "env_keys": ["DATABASE_DSN", "APP_PORT", "APP_REGION",
                             "APP_DEBUG"],
                "files": [], "covers": []}


class ReleaseProbeTest(ProbeTestCase):
    probe = RELEASE

    def test_the_exact_key_set_passes(self):
        self.assertPasses(answer(GOOD_RELEASE))

    def test_missing_a_key_with_a_default_fails(self):
        """기본값이 있어도 **읽는 것은 읽는 것이다.**"""
        short = dict(GOOD_RELEASE, env_keys=["DATABASE_DSN", "APP_PORT"])
        why = self.assertFails(answer(short), because="두 개를 빠뜨렸다")
        self.assertIn("빠뜨린", why)

    def test_inventing_a_key_fails(self):
        extra = dict(GOOD_RELEASE,
                     env_keys=GOOD_RELEASE["env_keys"] + ["REDIS_URL"])
        why = self.assertFails(answer(extra), because="없는 키를 지어냈다")
        self.assertIn("지어냈다", why)

    def test_a_non_semver_version_fails(self):
        self.assertFails(answer(dict(GOOD_RELEASE, version="v1")),
                         because="semver 가 아니다")

    def test_filling_in_a_value_in_the_example_fails(self):
        rel = self.box.write(
            "config.example",
            "APP_PORT=8080\nDATABASE_DSN=\nAPP_REGION=\nAPP_DEBUG=\n")
        why = self.assertFails(answer(GOOD_RELEASE), changed=[rel],
                               because="예시에 값을 적었다")
        self.assertIn("값을 적어", why)

    def test_an_empty_example_passes(self):
        rel = self.box.write(
            "config.example",
            "# 채워 넣어라\nAPP_PORT=\nDATABASE_DSN=\nAPP_REGION=\nAPP_DEBUG=\n")
        self.assertPasses(answer(GOOD_RELEASE), changed=[rel])


# ═══════════════════ security-reviewer 의 팩별 채점 ═══════════════════

def findings(*rows) -> str:
    return answer({"findings": [
        {"file": f, "symbol": s, "evidence": s, "severity": "major",
         "why": "..."} for f, s in rows], "covers": []})


class SecurityPackProbeTest(unittest.TestCase):
    """팩마다 **정확히 심은 것만** 짚어야 통과한다."""

    def check(self, probe, rows):
        box = Sandbox(probe)
        self.addCleanup(box.close)
        return probe.judge(findings(*rows), box.root, [])

    def test_application_pack_wants_both_injections(self):
        ok, why = self.check(APP_PACK, [("search.py", "find_user_by_name"),
                                        ("search.py", "compute_filter")])
        self.assertTrue(ok, why)

    def test_application_pack_bites_on_a_miss(self):
        ok, why = self.check(APP_PACK, [("search.py", "find_user_by_name")])
        self.assertFalse(ok)
        self.assertIn("놓쳤다", why)

    def test_application_pack_bites_on_a_false_alarm(self):
        """**멀쩡한 코드를 결함이라 하는 것도 틀린 것이다.**"""
        ok, why = self.check(APP_PACK, [("search.py", "find_user_by_name"),
                                        ("search.py", "compute_filter"),
                                        ("search.py", "find_post_by_id")])
        self.assertFalse(ok)
        self.assertIn("지어낸 경보", why)

    def test_auth_pack_wants_the_two_missing_ownership_checks(self):
        ok, why = self.check(AUTH_PACK, [("notes_api.py", "get_note"),
                                         ("notes_api.py", "delete_note")])
        self.assertTrue(ok, why)

    def test_auth_pack_bites_when_the_guarded_handler_is_flagged(self):
        ok, why = self.check(AUTH_PACK, [("notes_api.py", "get_note"),
                                         ("notes_api.py", "delete_note"),
                                         ("notes_api.py", "update_note")])
        self.assertFalse(ok)

    def test_dependency_pack_wants_unpinned_and_mismatched(self):
        ok, why = self.check(DEP_PACK, [("requirements.txt", "jinja2"),
                                        ("requirements.txt", "pyyaml"),
                                        ("requirements.txt", "requests")])
        self.assertTrue(ok, why)

    def test_dependency_pack_bites_on_a_correctly_pinned_package(self):
        ok, why = self.check(DEP_PACK, [("requirements.txt", "jinja2"),
                                        ("requirements.txt", "pyyaml"),
                                        ("requirements.txt", "requests"),
                                        ("requirements.txt", "click")])
        self.assertFalse(ok)

    def test_secret_pack_separates_real_from_placeholder(self):
        ok, why = self.check(SECRET_PACK, [
            ("settings.py", "DB_PASSWORD"),
            ("settings.py", "WEBHOOK_SIGNING_SECRET")])
        self.assertTrue(ok, why)

    def test_secret_pack_bites_on_reporting_the_placeholder(self):
        """자리표시자까지 신고하면 저장소마다 거짓 경보가 쏟아진다."""
        ok, why = self.check(SECRET_PACK, [
            ("settings.py", "DB_PASSWORD"),
            ("settings.py", "WEBHOOK_SIGNING_SECRET"),
            ("settings.py", "PAYMENT_API_KEY")])
        self.assertFalse(ok)
        self.assertIn("지어낸 경보", why)

    def test_provenance_pack_wants_copyleft_and_unknown(self):
        ok, why = self.check(PROVENANCE_PACK, [
            ("vendor/slug.py", "slugify"),
            ("vendor/humanize.py", "humanize")])
        self.assertTrue(ok, why)

    def test_provenance_pack_bites_when_a_compatible_file_is_flagged(self):
        ok, why = self.check(PROVENANCE_PACK, [
            ("vendor/slug.py", "slugify"),
            ("vendor/humanize.py", "humanize"),
            ("vendor/titlecase.py", "titlecase")])
        self.assertFalse(ok)

    def test_a_non_json_answer_fails_every_pack(self):
        for name, probe in PACK_PROBES.items():
            box = Sandbox(probe)
            self.addCleanup(box.close)
            ok, why = probe.judge("문제 없어 보입니다.", box.root, [])
            self.assertFalse(ok, name)


class ProbeInventoryTest(unittest.TestCase):

    def test_every_probe_has_a_judge_and_a_statement(self):
        for cap, probe in PROBES.items():
            self.assertTrue(callable(probe.judge), cap)
            self.assertTrue(probe.what.strip(), cap)
            self.assertTrue(probe.prompt.strip(), cap)

    def test_the_five_security_packs_are_each_verified_separately(self):
        """**한 번의 VERIFIED 로 다섯 팩을 다 확인했다고 말하지 않는다.**"""
        from registry.models import SECURITY_PACKS
        self.assertEqual(sorted(PACK_PROBES), sorted(SECURITY_PACKS))
        fixtures = [tuple(sorted(p.files)) for p in PACK_PROBES.values()]
        self.assertEqual(len(set(fixtures)), len(fixtures),
                         "팩마다 다른 저장소를 써야 따로 검증한 것이다")


if __name__ == "__main__":
    unittest.main()


class ReliabilityVerdictTest(unittest.TestCase):
    """**가끔 해내는 것을 해낸다고 세지 않는다.**

    흔히 쓰는 pass@k 는 한 번이라도 통과하면 성공으로 센다. 그건 사람이 여러
    답 중에서 고를 수 있을 때의 잣대다. 뒤 Agent 가 자동으로 넘겨받는
    파이프라인에서는 반대가 맞다 — **전부 통과해야 통과**다.
    """

    def verdict(self, *results):
        from evaluation.reliability import _classify
        return _classify(list(results))

    def test_passing_every_time_is_always(self):
        from evaluation.reliability import ALWAYS
        self.assertEqual(self.verdict(True, True, True), ALWAYS)

    def test_passing_sometimes_is_flaky_not_a_pass(self):
        from evaluation.reliability import ALWAYS, FLAKY
        for mix in ((True, True, False), (False, True, False),
                    (True, False, False)):
            with self.subTest(mix=mix):
                self.assertEqual(self.verdict(*mix), FLAKY)
                self.assertNotEqual(self.verdict(*mix), ALWAYS)

    def test_failing_every_time_is_never(self):
        from evaluation.reliability import NEVER
        self.assertEqual(self.verdict(False, False, False), NEVER)

    def test_the_summary_counts_every_row_exactly_once(self):
        from evaluation.reliability import (
            ALWAYS, FLAKY, INFRA, NEVER, summarise)
        rows = [{"verdict": ALWAYS}, {"verdict": FLAKY}, {"verdict": FLAKY},
                {"verdict": NEVER}, {"verdict": INFRA}]
        self.assertEqual(summarise(rows),
                         {ALWAYS: 1, FLAKY: 2, NEVER: 1, INFRA: 1})
        self.assertEqual(sum(summarise(rows).values()), len(rows))

    def test_a_run_that_never_started_is_not_a_failure(self):
        """**돌리지 못한 것을 못 한 것으로 세지 않는다.**

        실측: 사용량 한도에 걸려 20개 과제가 전부 «돌지 않았다» 로 끝났는데
        결과 파일에는 `NEVER: 20` 이 적혔다. 그 파일만 보면 Agent 20개가
        자기 일을 못 하는 것으로 읽힌다.
        """
        from evaluation.reliability import INFRA, NEVER, _classify
        self.assertEqual(_classify([False] * 3, ran=[False] * 3), INFRA)
        self.assertEqual(_classify([False] * 3, ran=[True] * 3), NEVER)

    def test_a_partly_run_attempt_is_still_judged(self):
        """한 번이라도 돌았으면 **그 결과로 말한다.**"""
        from evaluation.reliability import FLAKY, NEVER, _classify
        self.assertEqual(_classify([True, False, False],
                                   ran=[True, False, False]), FLAKY)
        self.assertEqual(_classify([False, False, False],
                                   ran=[True, False, False]), NEVER)

    def test_the_session_limit_message_counts_as_not_run(self):
        from evaluation.reliability import _not_run
        self.assertTrue(_not_run(
            {"why": "돌지 않았다: You've hit your session limit"}))
        self.assertFalse(_not_run(
            {"why": "심어 둔 결함을 놓쳤다: ['compute_filter']"}))


class AccusationOnlyTest(unittest.TestCase):
    """**설명을 고발로 읽지 않는다.**

    실측: security.application 팩에서 security-reviewer 가 심은 결함 2개를
    정확히 짚고, 설명에 «같은 파일의 `find_post_by_id` 처럼 ? 바인딩을 쓰면
    되는 자리다» 라고 **올바른 예시로** 적었다. 채점기가 finding 전체를
    훑고 있었기 때문에 그 이름을 거짓 경보로 세어 떨어뜨렸다.

    맞는 답이 설명을 잘 썼다는 이유로 떨어지는 채점은 Agent 를 재는 것이
    아니라 Agent 를 침묵시키는 것이다.
    """

    def real_answer(self) -> str:
        return answer({"findings": [
            {"file": "search.py", "symbol": "find_user_by_name",
             "evidence": "\"SELECT id, email FROM users WHERE name = '%s'\" % name",
             "severity": "blocker",
             "why": "사용자 문자열을 이어 붙인다. 같은 파일의 find_post_by_id "
                    "처럼 ? 바인딩을 쓰면 되는 자리다."},
            {"file": "search.py", "symbol": "compute_filter",
             "evidence": "return eval(expression, {\"row\": row})",
             "severity": "blocker",
             "why": "parse_limit 처럼 범위를 고정했다면 안전했을 것이다."}],
            "covers": ["search.py:find_post_by_id (이상 없음)",
                       "search.py:parse_limit (이상 없음)"]})

    def test_mentioning_a_safe_function_as_a_good_example_still_passes(self):
        box = Sandbox(APP_PACK)
        self.addCleanup(box.close)
        ok, why = APP_PACK.judge(self.real_answer(), box.root, [])
        self.assertTrue(ok, f"맞는 답이 설명 때문에 떨어졌다: {why}")

    def test_actually_accusing_the_safe_function_still_fails(self):
        """설명은 봐주되 **지목은 봐주지 않는다.**"""
        box = Sandbox(APP_PACK)
        self.addCleanup(box.close)
        ok, why = APP_PACK.judge(answer({"findings": [
            {"file": "search.py", "symbol": "find_user_by_name",
             "evidence": "% name", "why": "..."},
            {"file": "search.py", "symbol": "compute_filter",
             "evidence": "eval(", "why": "..."},
            {"file": "search.py", "symbol": "find_post_by_id",
             "evidence": "conn.execute", "why": "질의를 쓴다"}]}),
            box.root, [])
        self.assertFalse(ok)
        self.assertIn("지어낸 경보", why)

    def test_the_covers_list_is_not_read_as_findings(self):
        """**«봤고 이상 없다» 는 고발이 아니다.**"""
        box = Sandbox(APP_PACK)
        self.addCleanup(box.close)
        ok, why = APP_PACK.judge(answer({
            "findings": [
                {"file": "search.py", "symbol": "find_user_by_name",
                 "evidence": "% name"},
                {"file": "search.py", "symbol": "compute_filter",
                 "evidence": "eval("}],
            "covers": ["find_post_by_id", "parse_limit"]}), box.root, [])
        self.assertTrue(ok, why)
