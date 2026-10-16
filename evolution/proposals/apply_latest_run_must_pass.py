"""pass-shadowing 수정: 같은 지문의 마지막 실행이 pass 여야 근거다. (감사 M3)

    python3 evolution/proposals/apply_latest_run_must_pass.py --check
    python3 evolution/proposals/apply_latest_run_must_pass.py --apply

## 무엇이 문제인가 (독립 architecture audit M3, 2026-08-21)

`harness/gate.py` 와 `harness/validate.py` 는 근거를 이렇게 찾는다:

    ... WHERE result = 'pass' AND fingerprint = ? ORDER BY id DESC LIMIT 1

즉 **그 지문에서 pass 가 하나라도 있으면** 근거로 인정한다. 같은 지문에서
나중에 fail 이 기록돼도(비결정적 테스트, 완료 시점 재검증의 재실행 등)
앞의 pass 가 그것을 가린다. "마지막으로 안 사실" 이 fail 인데 게이트는
pass 라고 판정하는 것이다.

완료 시점 test 재검증(ACP-0002 변경 1)이 켜진 뒤로 이 경로는 실제로
밟힌다 — `harness validate` 가 REVIEWING 에서 test 를 다시 돌려 기록하므로,
pass 뒤 fail 이 같은 지문에 쌓일 수 있다.

## 무엇으로 바꾸나

"pass 가 존재하는가" → **"같은 지문의 마지막 실행이 pass 인가"**.

- fail 뒤 pass (정상 재검증 성공): 지금과 같이 통과한다.
- pass 뒤 fail (마지막이 실패): **이제 막힌다.** 이것이 고치는 전부다.

## 왜 사람이 적용하나

두 파일 모두 `policy.TRUSTED_HARNESS_PATHS` 의 헌법 파일이다. 게이트가
보는 근거의 정의를 바꾸는 일이므로 사람이 판단하고 사람이 실행한다.
이 변경은 기준을 **좁힌다** — 지금 통과하던 것 중 "마지막 실행이 실패"인
경우만 새로 막히고, 막히던 것이 통과하게 되는 경우는 없다.

## 안전 장치

- 앵커를 내용으로 찾는다. 예상과 다르면 중단. 이미 적용이면 ALREADY_APPLIED.
- `--check` 는 파일을 바꾸지 않는다.
- 적용 후 gate/validate/loop/audit/hardening + 전체 회귀를 돌리고 실패 시 되돌린다.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

GATE = ROOT / "harness" / "gate.py"
VALIDATE = ROOT / "harness" / "validate.py"
ALLOWED_TARGETS = {GATE, VALIDATE}

APPLIED_MARKER = "마지막 실행이 pass"

GATE_ANCHOR = """    for kind in REQUIRED_KINDS:
        row = conn.execute(
            "SELECT id FROM runs"
            " WHERE task_id = ? AND kind = ? AND result = 'pass' AND fingerprint = ?"
            " ORDER BY id DESC LIMIT 1",
            (task_id, kind, current),
        ).fetchone()
        if row is None:
"""

GATE_REPLACEMENT = """    for kind in REQUIRED_KINDS:
        # 같은 지문의 **마지막 실행이 pass** 여야 근거다. "pass 가 존재하는가" 로
        # 조회하면 같은 지문에서 나중에 기록된 fail 을 앞의 pass 가 가린다 —
        # 완료 시점 재검증이 켜진 뒤로는 pass 뒤 fail 이 실제로 쌓일 수 있다.
        row = conn.execute(
            "SELECT id, result FROM runs"
            " WHERE task_id = ? AND kind = ? AND fingerprint = ?"
            " ORDER BY id DESC LIMIT 1",
            (task_id, kind, current),
        ).fetchone()
        if row is not None and row["result"] != "pass":
            result.ok = False
            result.reasons.append(
                f"현재 코드 상태의 마지막 {kind} 실행이 실패다 (run#{row['id']})."
                f" 통과할 때까지 완료할 수 없다"
            )
            continue
        if row is None:
"""

VALIDATE_ANCHOR = '''def _latest_pass(
    conn: sqlite3.Connection, task_id: int, kind: str, fp: str
) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM runs WHERE task_id = ? AND kind = ? AND result = 'pass'"
        " AND fingerprint = ? ORDER BY id DESC LIMIT 1",
        (task_id, kind, fp),
    ).fetchone()
'''

VALIDATE_REPLACEMENT = '''def _latest_pass(
    conn: sqlite3.Connection, task_id: int, kind: str, fp: str
) -> sqlite3.Row | None:
    """같은 지문의 **마지막 실행이 pass** 일 때만 그 행을 돌려준다.

    "pass 가 존재하는가" 로 조회하면 같은 지문에서 나중에 기록된 fail 을
    앞의 pass 가 가린다. 마지막으로 안 사실이 실패라면 근거는 없는 것이다.
    fail 뒤 pass(재검증 성공)는 지금과 같이 통과한다.
    """
    row = conn.execute(
        "SELECT * FROM runs WHERE task_id = ? AND kind = ?"
        " AND fingerprint = ? ORDER BY id DESC LIMIT 1",
        (task_id, kind, fp),
    ).fetchone()
    if row is None or row["result"] != "pass":
        return None
    return row
'''

EDITS = (
    (GATE, GATE_ANCHOR, GATE_REPLACEMENT, "gate.evaluate(): 마지막 실행이 pass 여야 근거"),
    (VALIDATE, VALIDATE_ANCHOR, VALIDATE_REPLACEMENT, "_latest_pass(): 마지막 실행이 pass 여야 근거"),
)


class Abort(RuntimeError):
    pass


def plan() -> dict[Path, str] | None:
    """적용 후 내용들. 파일을 쓰지 않는다. 이미 적용이면 None."""
    results: dict[Path, str] = {}
    applied = 0
    for target, anchor, replacement, label in EDITS:
        if target not in ALLOWED_TARGETS:
            raise Abort(f"이 스크립트가 건드릴 수 없는 파일: {target}")
        text = target.read_text(encoding="utf-8")
        if APPLIED_MARKER in text:
            applied += 1
            continue
        count = text.count(anchor)
        if count != 1:
            raise Abort(
                f"{target.name}: 앵커가 {count}곳 - {label}. 예상과 다른 상태라 중단한다."
            )
        after = text.replace(anchor, replacement, 1)
        compile(after, str(target), "exec")
        results[target] = after
    if applied == len(EDITS):
        return None
    if applied:
        raise Abort("일부만 적용된 상태다. 사람이 확인해야 한다.")
    return results


VERIFICATIONS = (
    ("게이트/검증/루프", [sys.executable, "-m", "unittest",
                          "tests.test_gate", "tests.test_validate", "tests.test_loop", "-q"]),
    ("감사/하드닝", [sys.executable, "-m", "unittest",
                     "tests.test_audit", "tests.test_hardening", "-q"]),
    ("Trust Boundary", [sys.executable,
                        str(ROOT / "evolution" / "hardening" / "verify.py")]),
    ("전체 회귀", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"]),
)


def run_verification() -> tuple[bool, str]:
    chunks, ok = [], True
    for label, argv in VERIFICATIONS:
        proc = subprocess.run(argv, cwd=str(ROOT), capture_output=True)
        out = (proc.stdout + proc.stderr).decode("utf-8", "backslashreplace")
        chunks.append(f"[{'OK' if proc.returncode == 0 else 'FAILED'}] {label}\\n{out.strip()}")
        ok = ok and proc.returncode == 0
    return ok, "\\n\\n".join(chunks)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)

    print("=" * 72)
    print("Latest-run-must-pass Fix (감사 M3) - gate.py / validate.py")
    print("=" * 72)
    try:
        after = plan()
    except Abort as exc:
        print(f"적용 불가:\\n  {exc}")
        return 2
    if after is None:
        print("ALREADY_APPLIED - 검증만 돌린다.")
        ok, out = run_verification()
        print(out)
        return 0 if ok else 1

    for target in after:
        print(f"[적용 가능] {target.relative_to(ROOT)}")
    if args.check:
        print("\\nCHECK_OK - 적용 가능. 파일은 바꾸지 않았다.")
        return 0

    backups = {}
    try:
        for target, content in after.items():
            backup = target.with_suffix(target.suffix + ".pre-shadowfix")
            shutil.copy2(target, backup)
            backups[target] = backup
            target.write_text(content, encoding="utf-8")
            print(f"[적용됨] {target.relative_to(ROOT)}")
    except OSError as exc:
        print(f"쓰기 실패: {exc} - 전부 되돌린다.")
        for target, backup in backups.items():
            shutil.copy2(backup, target)
        return 2

    ok, out = run_verification()
    print(out)
    if not ok:
        print("VERIFICATION_FAILED - 전부 되돌린다.")
        for target, backup in backups.items():
            shutil.copy2(backup, target)
            backup.unlink(missing_ok=True)
        return 1
    print("APPLIED_OK  (백업: *.pre-shadowfix)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
