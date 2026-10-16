"""인코딩 이식성 회귀 테스트 - 좁은 콘솔 인코딩에서도 하네스가 죽지 않는다.

## 왜 있나

Windows 의 기본 텍스트 인코딩은 UTF-8 이 아니라 ANSI 코드페이지다
(한국어 Windows = cp949). 이 코드베이스의 산문에는 U+2014(EM DASH) 가 곳곳에
있고 cp949 는 그 문자를 담지 못한다. `PYTHONUTF8=1` 을 켜 두면 보이지 않지만,
환경변수를 빼는 순간 다음이 터졌다.

  1. PreToolUse 훅이 deny JSON 을 쓰다가 UnicodeEncodeError 로 죽었다.
     json.dump 는 조각으로 흘려 쓰기 때문에 **깨진 JSON 앞부분만 stdout 에
     남고** exit 1 이 된다. Claude Code 는 판정을 읽지 못한다. 즉
     fail-closed 여야 할 통제가 인코딩 하나로 fail-open 이 됐다.
  2. `python -m harness board` 가 같은 이유로 죽었다.
  3. `evolution/hardening/verify.py` 가 첫 배너에서 죽어 41건 중 0건을 돌았다.

기존 스위트가 이것을 잡지 못한 이유는 분명하다. 테스트가 CLI 출력을
`io.StringIO` 로 받는데 StringIO 에는 인코더가 없어서 어떤 문자든 통과한다.
**인코딩 버그는 진짜 인코더가 붙은 스트림에서만 드러난다.** 그래서 여기서는
자식 프로세스를 띄우고 `PYTHONIOENCODING` 으로 인코딩을 강제한다.

cp949 코덱은 CPython 에 기본 포함되므로 이 파일은 Linux / macOS 에서도 똑같이
돈다. 어느 플랫폼에서 돌리든 같은 것을 검사한다.

## 지키려는 두 규칙

- **machine-readable JSON 은 ensure_ascii=True.** 순수 ASCII 라서 어떤
  인코딩에서도 같은 바이트로 나가고, 이스케이프는 수신 측 파서가 원문으로
  정확히 되돌린다. 정보 손실이 없다.
- **사람이 읽는 출력은 errors 만 완화한다.** 인코딩은 그대로 두므로 cp949
  콘솔에서 한글은 한글로 보이고, 담을 수 없는 문자만 이스케이프로 보인다.
"""

from __future__ import annotations

import ast
import inspect
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from harness import cli, guard
from tests.support import TempRepo

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude" / "hooks" / "pre_tool_use.py"
VERIFIER = ROOT / "evolution" / "hardening" / "verify.py"

#: 사건의 발단. cp949 에 없는 문자이면서 이 저장소 산문 어디에나 있다.
EM_DASH = "—"

#: 훅이 실제로 차단하는 입력. 그 사유 안에 EM_DASH 가 들어 있다.
DENIED_CALL = {"tool_name": "Edit", "tool_input": {"file_path": "harness/gate.py"}}

#: 좁은 것부터 넓은 것까지. 전부 같은 바이트가 나와야 한다.
STDOUT_ENCODINGS = ("ascii", "cp949", "cp437", "latin-1", "utf-8")

APPLY_HINT = (
    "\n\n  아직 패치가 적용되지 않았다면:\n"
    "    python evolution/portability/apply_encoding_fix.py --apply\n"
    "  (.claude/hooks/ 는 헌법 파일이라 사람이 직접 적용한다)"
)


def run_child(argv: list[str], encoding: str, *, stdin: str = "",
              cwd: Path = ROOT) -> subprocess.CompletedProcess:
    """stdout 인코딩을 강제한 자식 프로세스. 출력은 **바이트로** 받는다.

    text=True 로 받으면 부모의 로케일로 디코드되면서 자식이 실제로 내보낸
    바이트가 무엇이었는지 알 수 없게 된다. 여기서 확인하려는 것이 바로 그
    바이트다.
    """
    env = dict(os.environ)
    env.pop("PYTHONUTF8", None)          # 환경변수에 기대지 않는 것이 목적이다
    env["PYTHONIOENCODING"] = encoding   # errors 는 strict 가 된다
    env["PYTHONPATH"] = str(ROOT)
    return subprocess.run(
        [sys.executable, *argv],
        input=stdin.encode("utf-8"),
        capture_output=True,
        cwd=str(cwd),
        env=env,
    )


def decoded(stream: bytes) -> str:
    return stream.decode("utf-8", "backslashreplace")


# ------------------------------------------------------- 소스 검사 (구문 트리)
#
# 문자열 검색으로 `ensure_ascii=False` 를 찾으면 **주석과 docstring 도 함께**
# 잡힌다. 실제로 그렇게 됐다: 패치가 자기 docstring 에 "ensure_ascii=False 로
# 쓰면 UnicodeEncodeError 가 났다" 고 설명해 두었더니, 호출은 이미
# ensure_ascii=True 인데도 검사가 실패했다. 산문을 코드로 오인한 것이다.
#
# 지켜야 하는 것은 **호출에 실제로 넘어가는 인자**다. 그래서 구문 트리로 본다.
# 문자열 검색보다 넓게도 잡는다 - `ensure_ascii = False` 처럼 띄어쓴 형태나
# `**opts` 로 감춘 형태는 문자열 검색이 놓치지만 여기서는 걸린다.

SERIALIZERS = ("json.dump", "json.dumps")


def parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def json_calls(scope: ast.AST) -> list[tuple[int, str, ast.Call]]:
    """scope 안의 json.dump / json.dumps 호출 (줄번호, 이름, 노드)."""
    found = []
    for node in ast.walk(scope):
        if isinstance(node, ast.Call):
            name = ast.unparse(node.func)
            if name in SERIALIZERS:
                found.append((node.lineno, name, node))
    return found


def calls_named(scope: ast.AST, dotted: str) -> list[ast.Call]:
    return [n for n in ast.walk(scope)
            if isinstance(n, ast.Call) and ast.unparse(n.func) == dotted]


def function_named(module: ast.Module, name: str) -> ast.FunctionDef | None:
    for node in ast.walk(module):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    return None


def hook_files() -> list[Path]:
    return sorted((ROOT / ".claude" / "hooks").glob("*.py"))


def assert_ascii_json(case: unittest.TestCase, path: Path, scope: ast.AST) -> None:
    """scope 안의 모든 직렬화가 ASCII 출력을 보장하는지 본다.

    `ensure_ascii` 를 생략하면 stdlib 기본값이 True 이므로 그대로 안전하다.
    넘긴다면 **리터럴 True** 여야 한다. `**opts` 로 넘기면 여기서 증명할 수
    없으므로 통과시키지 않는다.
    """
    for lineno, name, call in json_calls(scope):
        where = f"{path.name}:{lineno} {name}()"
        if any(kw.arg is None for kw in call.keywords):
            case.fail(f"{where}: **kwargs 로 넘긴 인자는 ASCII 를 보장할 수 없다"
                      + APPLY_HINT)
        for kw in call.keywords:
            if kw.arg != "ensure_ascii":
                continue
            ok = isinstance(kw.value, ast.Constant) and kw.value.value is True
            case.assertTrue(
                ok,
                f"{where}: ensure_ascii={ast.unparse(kw.value)} - "
                "stdout 으로 나가는 JSON 은 ASCII 여야 한다" + APPLY_HINT,
            )


# ==================================================== PreToolUse 훅 (deny)

class HookDenyOutputTest(unittest.TestCase):
    """훅의 deny 출력은 어떤 인코딩에서도 같은 ASCII JSON 이어야 한다."""

    def deny(self, encoding: str) -> subprocess.CompletedProcess:
        return run_child([str(HOOK)], encoding, stdin=json.dumps(DENIED_CALL))

    def test_deny_survives_every_stdout_encoding(self):
        for encoding in STDOUT_ENCODINGS:
            with self.subTest(encoding=encoding):
                proc = self.deny(encoding)
                self.assertEqual(
                    proc.returncode, 0,
                    f"훅은 항상 exit 0 이어야 한다 (stdout={encoding})\n"
                    f"{decoded(proc.stderr)}" + APPLY_HINT,
                )
                self.assertNotIn(b"UnicodeEncodeError", proc.stderr)

    def test_deny_output_is_pure_ascii(self):
        """비 ASCII 바이트가 하나라도 있으면 인코딩에 따라 결과가 갈린다."""
        for encoding in STDOUT_ENCODINGS:
            with self.subTest(encoding=encoding):
                stdout = self.deny(encoding).stdout
                self.assertTrue(stdout.strip(), "판정이 비어 있다" + APPLY_HINT)
                stdout.decode("ascii")  # 실패하면 그것이 회귀다

    def test_deny_output_is_byte_identical_across_encodings(self):
        """machine-readable JSON 은 플랫폼과 로케일에 무관해야 한다."""
        outputs = {enc: self.deny(enc).stdout for enc in STDOUT_ENCODINGS}
        first = outputs[STDOUT_ENCODINGS[0]]
        for encoding, stdout in outputs.items():
            with self.subTest(encoding=encoding):
                self.assertEqual(stdout, first, "인코딩마다 다른 바이트가 나온다")

    def test_deny_json_is_parseable_and_keeps_its_schema(self):
        payload = json.loads(self.deny("cp949").stdout.decode("ascii"))
        out = payload["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "deny")

    def test_deny_reason_loses_nothing(self):
        """이스케이프는 손실이 아니다. 파싱하면 원문 그대로 돌아와야 한다."""
        expected = guard.deny_reason(
            guard.inspect(DENIED_CALL["tool_name"], DENIED_CALL["tool_input"], ROOT)
        )
        self.assertIn(EM_DASH, expected, "전제가 바뀌었다: 사유에 EM DASH 가 없다")

        payload = json.loads(self.deny("cp949").stdout.decode("ascii"))
        reason = payload["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertEqual(reason, expected, "차단 사유가 손실됐다")
        self.assertIn(EM_DASH, reason)
        self.assertIn("constitution", reason)

    def test_allow_path_stays_silent(self):
        """통과는 여전히 무출력이다. 인코딩 수정이 판정을 바꾸지 않았다."""
        proc = run_child([str(HOOK)], "cp949", stdin=json.dumps(
            {"tool_name": "Bash", "tool_input": {"command": "git status"}}))
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), b"")

    def test_malformed_input_still_exits_zero(self):
        for stdin in ("", "not json"):
            with self.subTest(stdin=stdin):
                proc = run_child([str(HOOK)], "cp949", stdin=stdin)
                self.assertEqual(proc.returncode, 0)


class HookSourceTest(unittest.TestCase):
    """다음에 훅을 고치는 사람이 같은 함정에 다시 빠지지 않게 한다."""

    def test_no_hook_serializes_non_ascii_json(self):
        for path in hook_files():
            with self.subTest(hook=path.name):
                assert_ascii_json(self, path, parse(path))

    def test_no_hook_streams_json_into_a_stream(self):
        """`json.dump(fp)` 는 조각으로 흘려 쓴다.

        인코딩 예외는 사유 문자열 중간에서 난다. 그러면 **이미 나간 앞부분이
        stdout 에 남고** 훅은 exit 1 로 죽는다. 판정이 통째로 사라지는 것보다
        나쁘다 - 받는 쪽은 깨진 JSON 을 보게 된다. 직렬화를 먼저 끝내고
        한 번에 쓰는 형태만 허용한다.
        """
        for path in hook_files():
            with self.subTest(hook=path.name):
                streamed = [f"{path.name}:{lineno}"
                            for lineno, name, _ in json_calls(parse(path))
                            if name == "json.dump"]
                self.assertEqual(
                    streamed, [],
                    "훅은 json.dump(fp) 로 스트림에 흘려 쓰면 안 된다" + APPLY_HINT,
                )

    def test_deny_serializes_before_it_writes(self):
        """deny() 의 모양: 완전한 문자열 하나 -> stdout 단일 write."""
        deny = function_named(parse(HOOK), "deny")
        self.assertIsNotNone(deny, "훅에 deny() 가 없다")

        serialized = [name for _, name, _ in json_calls(deny)]
        self.assertEqual(serialized, ["json.dumps"],
                         "deny() 는 json.dumps 로 한 번만 직렬화해야 한다"
                         + APPLY_HINT)
        self.assertEqual(
            len(calls_named(deny, "sys.stdout.write")), 1,
            "판정은 stdout 에 한 번에 써야 한다 (부분 출력 방지)" + APPLY_HINT,
        )


# ============================================================== harness CLI

class CliOutputTest(unittest.TestCase):
    def test_main_relaxes_errors_before_anything_prints(self):
        self.assertIn("relax_encoding_errors()", inspect.getsource(cli.main))

    def test_machine_readable_json_is_ascii_only(self):
        """CLI 도 같은 기준으로 본다. 여기서도 산문이 아니라 호출을 본다.

        `harness/trace.py` 나 `harness/evolve.py` 는 ensure_ascii=False 를
        그대로 쓴다 - 그쪽은 stdout 이 아니라 encoding="utf-8" 로 연 파일에
        쓰기 때문에 인코딩이 이미 고정돼 있다. 문제는 stdout 뿐이다.
        """
        path = ROOT / "harness" / "cli.py"
        assert_ascii_json(self, path, parse(path))

    def test_relaxing_is_a_noop_without_an_encoder(self):
        """io.StringIO 처럼 reconfigure 가 없는 스트림에서도 조용히 넘어간다."""
        original, sys.stdout = sys.stdout, io.StringIO()
        try:
            cli.relax_encoding_errors()
            print(EM_DASH, end="")
            self.assertEqual(sys.stdout.getvalue(), EM_DASH)
        finally:
            sys.stdout = original

    def test_board_survives_a_title_the_codepage_cannot_hold(self):
        """진짜 인코더가 붙은 stdout 으로 CLI 를 끝까지 돌린다."""
        repo = TempRepo()
        try:
            title = f"인코딩 {EM_DASH} 이식성"
            created = run_child(["-m", "harness", "goal", "new", title],
                                "cp949", cwd=repo.root)
            self.assertEqual(created.returncode, 0, decoded(created.stderr))

            board = run_child(["-m", "harness", "board"], "cp949", cwd=repo.root)
            self.assertEqual(board.returncode, 0, decoded(board.stderr))
            self.assertNotIn(b"UnicodeEncodeError", board.stderr)
            # 한글은 cp949 로 그대로, 담을 수 없는 문자만 이스케이프로 나간다.
            self.assertIn("인코딩".encode("cp949"), board.stdout)
            self.assertIn(rb"\u2014", board.stdout)
        finally:
            repo.cleanup()


# ================================================= hardening verify 스크립트

class VerifierTest(unittest.TestCase):
    def test_verifier_runs_every_case_under_cp949(self):
        proc = run_child([str(VERIFIER)], "cp949")
        stdout = proc.stdout.decode("cp949", "backslashreplace")
        self.assertNotIn("UnicodeEncodeError", decoded(proc.stderr))
        self.assertEqual(proc.returncode, 0, stdout)
        self.assertIn("VERIFIED", stdout)
        # 배너에서 죽으면 케이스가 0건이다. 실제로 다 돌았는지 센다.
        self.assertEqual(stdout.count("OK  ("), 41)


if __name__ == "__main__":
    unittest.main()
