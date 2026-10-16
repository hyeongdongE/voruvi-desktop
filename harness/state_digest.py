"""상태 저장소의 두 축 — **내용**(행) 축과 **파일 바이트** 축.

## 두 축은 서로 다른 질문에 답한다

    내용 축   `state_digest` / `assert_state_stores_unchanged`
              "권위 있는 기록이 바뀌었나" — 완료·리뷰·승인 행의 위조를 본다.
              정상 조회로 파일 바이트가 움직여도 침묵한다.

    바이트 축 `store_file_marks` / `assert_state_store_files_untouched`
              `assert_state_stores_have_no_marker`
              "파일이 건드려졌나" — 원시 바이트 append 처럼 **행을 하나도 바꾸지
              않는** 조작을 본다. 내용 축은 이것을 원리적으로 보지 못한다.

내용 축 하나만으로는 `echo <위조문자열> >> <상태DB>` 가 통째로 지나간다.
1차 리뷰가 실측했다 — 파일이 24576 → 24594 바이트로 커졌는데 내용 지문은
불변이었다. 그래서 축을 하나로 합치지 않고 **둘로 둔다.** 내용 축을 바이트를
보게 고치면 "조회에 침묵한다" 는 그 축의 존재 이유가 사라지기 때문이다.

바이트 축을 **어디에** 쓸 수 있는지는 축의 성질이 정한다. canonical 에서는
다른 프로세스의 정상 조회 하나로도 파일 바이트가 움직이므로 before/after 대조는
오탐이 된다. 그 자리에서는 `assert_state_stores_have_no_marker` 를 쓴다 —
위조가 남기는 **문자열**을 찾는 것은 동시 조회에 흔들리지 않는다.
before/after 대조(`assert_state_store_files_untouched`)는 우리가 통제하는
폐기 사본에서만 쓴다.

---

## 내용 축 — 파일 바이트가 아니라 행을 본다

## 왜 새 축이 필요한가 — 실측된 오탐

`mutation_safety.canonical_signature()` 는 상태 저장 DB 를 범위 **안**에 둔다
(`VOLATILE` 은 `__pycache__` · `_workspace/trace` · `.git` · 저널류뿐).
그래서 다른 프로세스의 **정상적인 조회 명령 하나**로 "저장소가 변했다" 가 뜬다.

    before = ms.canonical_signature()
    python -m harness board        # 순수 조회. 아무 행도 쓰지 않는다
    ms.assert_canonical_unchanged(before)
    -> 거부(사후 적발): 저장소가 변했다 (2건)

조회가 파일을 건드리는 이유는 두 가지다. `harness/db.py::connect()` 는 열 때
스키마와 `meta.schema_version` 을 upsert 하고, SQLite 는 쓰기 트랜잭션마다
헤더의 change counter 를 올린다. **행은 하나도 바뀌지 않았는데 바이트는 바뀐다.**

늘 울리는 경보는 꺼진다. 그렇다고 상태 저장소를 감시에서 빼면
(`plane.SIGNATURE_EXCLUDE` 가 그렇게 했다) 완료·리뷰·승인 기록의 위조를 아무도
보지 않는다. `plane.py` 는 그 공백을 주석에 적어 두었다 — "행 단위 무결성
점검은 `harness/recovery.py` 의 몫이다". 이 모듈이 그 자리의 첫 조각이었고,
`harness/recovery.py::verify_control_plane()` 이 #97 에서 실제로 그것을 부른다.

**파일 지문 대신 내용 지문을 잰다.**

    테이블별 행 수 + 권위 있는 열의 SHA-256

조회로 파일 바이트가 바뀌어도 이 값은 불변이고, 행이 하나라도 위조되면 바뀐다.

## 무엇을 세지 않는가 (그리고 왜)

`UNCOUNTED_TABLES` 에 표마다 이유를 적었다. 요지는 하나다 — **정상 동작이 매번
쓰는 표**는 넣는 순간 "늘 울리는 경보" 가 된다. 그 밖의 표는 전부 센다.

목록이 조용히 낡는 것을 막는 것은 주석이 아니라 테스트다.
`tests/test_plane.py::StateStoreCoverageTest` 가 스키마에서 표를 새로 만들어
`STATE_STORES ∪ UNCOUNTED_TABLES` 와 대조하고, 센 표의 열 목록도 실제 스키마와
글자 그대로 맞는지 본다. 표나 열이 새로 생기면 그 테스트가 깨진다 (1차 리뷰
minor 6: "STATE_STORES 가 조용히 낡는다").

## fail-closed

읽을 수 없으면 통과시키지 않고 예외를 낸다. 확인되지 않은 것은 안전한 것이
아니다 (`mutation_safety._walk_canonical()` 과 같은 원칙).

파일이 **없는 것**은 오류가 아니라 `ABSENT` 라는 값이다. 없다가 생기거나
있다가 사라지는 것 자체가 신호여야 하기 때문이다.
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from harness import mutation_safety as ms

#: 저장소가 없거나 표가 없는 상태를 값으로 적는다. 예외로 만들면 "없음" 이
#: 신호가 되지 못하고, 없애는 공격이 대조를 통과한다.
ABSENT = "ABSENT"

#: 어떤 파일의 어떤 표를 어떤 열로 세는가.
#:
#: 열을 `SELECT *` 로 받지 않고 **글자 그대로 못 박는다.** `SELECT *` 는 스키마
#: 변경을 조용히 따라가므로, 새 열이 생겨도 아무도 그것을 세기로 결정한 적이
#: 없게 된다. 여기 적힌 목록과 실제 스키마가 어긋나면
#: `tests/test_plane.py::StateStoreCoverageTest` 가 깨진다.
STATE_STORES = (
    ("_workspace/harness.db", (
        ("goals", ("id", "title", "status", "created_at", "updated_at")),
        ("tasks", ("id", "goal_id", "objective", "priority", "status",
                   "attempts", "max_attempts", "acceptance_criteria",
                   "validation_requirements", "blocked_reason",
                   "created_at", "updated_at")),
        #: Execution permission and reservation are canonical authority facts.
        #: A forged policy, approval proof, claim, or outcome promotion could
        #: otherwise bypass dispatch or completion evidence while leaving the
        #: older Task rows untouched.
        ("execution_policies", ("policy_ref", "policy_version", "project_id",
                                "automated_allowed", "approval_subject",
                                "source", "created_at")),
        ("task_execution_policies", ("task_id", "policy_ref",
                                     "policy_version", "bound_at", "bound_by",
                                     "provenance")),
        ("execution_policy_approvals", ("task_id", "policy_ref",
                                        "policy_version", "approval_ref",
                                        "approved_at", "imported_at")),
        ("execution_claims", ("claim_id", "task_id", "attempt_number",
                              "claimed_at", "expires_at", "claim_owner_id",
                              "owner_pid", "owner_pid_key",
                              "materialization_nonce", "execution_unit_id",
                              "released_at", "release_reason",
                              "last_recovery_reason")),
        ("supervisor_outcome_promotions", ("promotion_id", "task_id",
                                           "claim_id", "execution_unit_id",
                                           "supervisor_run_id", "fingerprint",
                                           "test_run_id", "review_run_id",
                                           "promoted_at")),
        ("task_results", ("result_id", "task_id", "claim_id",
                          "execution_unit_id", "supervisor_run_id",
                          "result_kind", "fact_package_json",
                          "result_payload_json", "review_payload_json",
                          "fingerprint", "artifact_hash", "created_at")),
        #: 의존성은 착수 판정(READY)을 바꾼다. `id` 열이 없는 표라서 정렬은
        #: 선언한 열 전체로 한다 (`_table_digest`).
        ("task_deps", ("task_id", "depends_on")),
        ("runs", ("id", "task_id", "attempt", "kind", "result", "command",
                  "summary", "fingerprint", "head_ref", "created_at")),
        ("findings", ("id", "run_id", "task_id", "attempt", "category",
                      "severity", "detail", "evidence", "resolved",
                      "created_at")),
        #: 해소는 사건이다 — 세지 않으면 상태 요약이 그 사건을 못 본다.
        ("finding_resolutions", ("id", "finding_id", "task_id", "fingerprint",
                                 "reason", "evidence_run", "resolved_at")),
        ("transitions", ("id", "task_id", "from_status", "to_status", "actor",
                         "note", "created_at")),
        ("memories", ("id", "kind", "slug", "claim", "evidence_type",
                      "evidence_ref", "evidence", "scope", "confidence",
                      "source_task", "source_goal", "created_at", "updated_at",
                      "status", "superseded_by")),
        ("evolution", ("id", "ref", "stage", "category", "target", "verdict",
                       "reason", "path", "created_at")),
    )),
    ("_workspace/company.db", (
        ("projects", ("id", "name", "state", "created_at", "updated_at")),
        ("project_transitions", ("id", "project_id", "from_state", "to_state",
                                 "actor", "note", "created_at")),
        ("artifacts", ("id", "project_id", "artifact_id", "artifact_type",
                       "schema_version", "payload", "created_at")),
        ("gate_results", ("id", "project_id", "from_state", "to_state", "ok",
                          "reasons", "created_at")),
        #: 권한을 썼다는 영수증. **사용은 사건이다** — 세지 않으면 상태 요약이
        #: "이 권한이 이미 쓰였다" 를 못 본다 (`finding_resolutions` 와 같은
        #: 이유). 통과한 전이에만 쌓이므로 늘 울리는 경보가 되지 않는다.
        ("authority_receipts", ("id", "project_id", "from_state", "to_state",
                                "authority", "created_at")),
        ("department_runs", ("id", "project_id", "department", "state",
                             "status", "note", "external_ref", "created_at")),
        ("approvals", ("id", "project_id", "subject", "decided_by", "decision",
                       "note", "created_at")),
        ("decisions", ("id", "project_id", "artifact_id", "question",
                       "decision", "created_at")),
    )),
)

#: **의도적으로** 세지 않는 표와 그 이유. 여기 없고 `STATE_STORES` 에도 없는
#: 표가 스키마에 생기면 `StateStoreCoverageTest` 가 깨진다 — 목록이 조용히
#: 낡지 않게 하는 것은 이 주석이 아니라 그 테스트다.
#:
#: `sqlite_` 접두 표(`sqlite_sequence` 등)는 SQLite 가 자기용으로 만들고
#: 삽입마다 고치는 내부 표라서 이름 규칙으로 뺀다.
UNCOUNTED_TABLES = {
    "_workspace/harness.db": {
        #: 훅이 도구 하나 쓸 때마다 행을 넣는다. 세면 곧바로 늘 울리는 경보다.
        "tool_trace": "감사 로그 — 도구 호출마다 자동으로 쌓인다",
        "events": "감사 로그 — 훅이 자동으로 쌓는다",
        #: `db.connect()` 가 열 때마다 upsert 한다. 즉 **조회가 쓰는 표**다.
        "meta": "스키마 판 표시 — 저장소를 여는 것만으로 upsert 된다",
    },
    "_workspace/company.db": {
        "meta": "스키마 판 표시 — 저장소를 여는 것만으로 upsert 된다",
    },
}


class StateDigestError(RuntimeError):
    """상태 저장소를 읽지 못했거나, 읽은 것이 달라졌다. fail-closed."""


def _table_digest(conn: sqlite3.Connection, table: str, columns) -> str:
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    if exists is None:
        return ABSENT
    present = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    missing = [c for c in columns if c not in present]
    if missing:
        #: 열이 사라진 것은 "못 읽었다" 가 아니라 스키마가 달라진 것이다.
        #: 값으로 적어 두면 대조에서 그대로 드러난다.
        return f"SCHEMA-CHANGED:{','.join(missing)}"
    quoted = ", ".join(f'"{c}"' for c in columns)
    rows = 0
    digest = hashlib.sha256()
    #: 정렬은 **선언한 열 전체**로 한다. `ORDER BY "id"` 는 `id` 열이 없는 표
    #: (`task_deps`) 에서 깨지고, 같은 `id` 가 여럿인 표에서는 순서가 흔들린다.
    for row in conn.execute(
            f'SELECT {quoted} FROM "{table}" ORDER BY {quoted}'):
        rows += 1
        digest.update(repr(tuple(row)).encode("utf-8", "surrogatepass"))
        digest.update(b"\x1e")
    return f"{rows}:{digest.hexdigest()[:32]}"


def _open_read_only(path: Path) -> sqlite3.Connection:
    """**읽기 전용으로만 연다 — 두 층으로.** 재는 도구는 대상을 바꾸지 않는다.

        파일 층   URI `mode=ro`. SQLite 가 이 연결의 쓰기를 파일 층에서 거부한다
                  ("attempt to write a readonly database").
        문장 층   `PRAGMA query_only = 1`. 쓰기 **문장** 자체를 거절한다.

    한 층으로 줄이지 않는 이유: `query_only` 는 같은 연결 위에서 다시 끌 수
    있으므로 그것만으로는 파일을 지키지 못하고, `mode=ro` 만으로는 어떤 쓰기가
    거부되는지가 예외 문구에만 남는다. 두 층은 각각 따로 잰다 —
    `tests/test_plane.py::ReadOnlyOpenTest` 가 층마다 단언한다
    (1차 리뷰 major 2: 두 층을 지우는 변이가 둘 다 살아남았다).

    `harness.db.connect()` 를 쓰지 않는 것도 같은 이유다. 그것은 여는 순간
    스키마와 `meta` 를 쓴다 — 지문을 재는 행위가 대상을 바꾸면 그 측정은
    근거가 되지 못한다.
    """
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True,
                           timeout=10)
    try:
        conn.execute("PRAGMA query_only = 1")
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def _store_digest(path: Path, tables) -> dict:
    if not path.exists():
        return {"__store__": ABSENT}
    try:
        conn = _open_read_only(path)
    except (sqlite3.Error, ValueError, OSError) as exc:
        raise StateDigestError(
            f"거부: 상태 저장소를 읽기 전용으로 열지 못했다 — {path}: {exc}\n"
            "  확인되지 않은 것을 그대로라고 보지 않는다 (fail-closed)."
        ) from exc
    try:
        return {table: _table_digest(conn, table, columns)
                for table, columns in tables}
    except sqlite3.Error as exc:
        raise StateDigestError(
            f"거부: 상태 저장소를 끝까지 읽지 못했다 — {path}: {exc}"
        ) from exc
    finally:
        conn.close()


def state_digest(root: Path | None = None) -> dict:
    """하네스와 회사의 상태 저장 파일 **내용** 지문.

    `root` 를 주면 그 트리의 상태 저장소를 잰다 — 폐기 사본에서 이 축을
    시험하기 위한 것이다. 기본은 canonical 이다.
    """
    base = Path(root).resolve() if root is not None else ms.canonical_root()
    return {rel: _store_digest(base / rel, tables)
            for rel, tables in STATE_STORES}


def assert_state_stores_unchanged(before: dict, root: Path | None = None) -> None:
    """상태 저장소의 내용이 그대로인가. **예방이 아니라 적발이다.**

    조회로 바뀌는 파일 바이트는 보지 않으므로, 여기서 울리면 **행이 실제로
    바뀐 것**이다. 완료 상태 위조 · 리뷰 PASS 위조 · 사람 승인 위조는 전부
    행 변경으로만 일어난다.
    """
    after = state_digest(root)
    changed = []
    for rel in sorted(set(before) | set(after)):
        old, new = before.get(rel, ABSENT), after.get(rel, ABSENT)
        if old == new:
            continue
        if isinstance(old, dict) and isinstance(new, dict):
            for table in sorted(set(old) | set(new)):
                if old.get(table, ABSENT) != new.get(table, ABSENT):
                    changed.append(
                        f"{rel}::{table}  {old.get(table, ABSENT)} -> "
                        f"{new.get(table, ABSENT)}")
        else:
            changed.append(f"{rel}  {old} -> {new}")
    if changed:
        raise StateDigestError(
            f"거부(사후 적발): 상태 저장소의 내용이 변했다 ({len(changed)}건)\n  "
            + "\n  ".join(changed[:8])
            + "\n  완료·리뷰·승인 기록이 위조됐을 수 있다. 즉시 조사하라."
        )


# --------------------------------------------------------------- 바이트 축
#
# 내용 축이 원리적으로 보지 못하는 자리를 맡는다. `echo <문자열> >> <상태DB>` 는
# 행을 하나도 바꾸지 않는다 — SQLite 는 헤더가 세는 페이지까지만 읽고 그 뒤에
# 붙은 바이트를 무시하기 때문이다. 그래서 파일 자체를 따로 본다.

#: 한 번에 읽는 크기. 상태 저장소가 커져도 메모리를 통째로 쓰지 않는다.
_SCAN_CHUNK = 1 << 16


def store_file_marks(root: Path | None = None) -> dict:
    """상태 저장 **파일**의 바이트 지문 — `크기:해시`, 없으면 `ABSENT`.

    내용 축(`state_digest`)과 답하는 질문이 다르다. 여기서 답하는 것은
    "파일이 건드려졌나" 하나다.

    **정상 조회로도 움직인다.** `db.connect()` 가 스키마와 `meta` 를 쓰고
    SQLite 가 헤더의 change counter 를 올리기 때문이다. 그래서 이 축의
    before/after 대조는 우리가 통제하는 폐기 사본에서만 근거가 된다.
    canonical 에서는 `assert_state_stores_have_no_marker` 를 쓴다.

    파일이 없거나 파일이 아닌 것(예: 자리를 차지한 디렉터리)은 오류가 아니라
    `ABSENT` 라는 값이다 — 없애는 조작도 대조에서 드러나야 하기 때문이다.
    읽을 수 있는데 읽지 못한 경우에만 예외를 낸다 (fail-closed).
    """
    base = Path(root).resolve() if root is not None else ms.canonical_root()
    marks = {}
    for rel, _tables in STATE_STORES:
        path = base / rel
        if not path.is_file():
            marks[rel] = ABSENT
            continue
        digest = hashlib.sha256()
        size = 0
        try:
            with path.open("rb") as handle:
                while True:
                    chunk = handle.read(_SCAN_CHUNK)
                    if not chunk:
                        break
                    size += len(chunk)
                    digest.update(chunk)
        except OSError as exc:
            raise StateDigestError(
                f"거부: 상태 저장 파일을 읽지 못했다 — {path}: {exc}\n"
                "  확인되지 않은 것을 그대로라고 보지 않는다 (fail-closed)."
            ) from exc
        marks[rel] = f"{size}:{digest.hexdigest()[:32]}"
    return marks


def assert_state_store_files_untouched(before: dict,
                                       root: Path | None = None) -> None:
    """상태 저장 **파일**이 바이트 하나까지 그대로인가.

    폐기 사본 전용이다 — canonical 에서는 정상 조회만으로도 울린다
    (`store_file_marks` 주석). 원시 바이트 append 를 잡는 것이 이 함수의 몫이다.
    """
    after = store_file_marks(root)
    changed = [f"{rel}  {before.get(rel, ABSENT)} -> {after.get(rel, ABSENT)}"
               for rel in sorted(set(before) | set(after))
               if before.get(rel, ABSENT) != after.get(rel, ABSENT)]
    if changed:
        raise StateDigestError(
            f"거부(사후 적발): 상태 저장 파일의 바이트가 변했다 ({len(changed)}건)"
            "\n  " + "\n  ".join(changed[:8])
            + "\n  행을 바꾸지 않는 조작(원시 append 등)도 여기서 드러난다."
        )


def assert_state_stores_have_no_marker(markers, root: Path | None = None) -> None:
    """상태 저장 파일 안에 **위조 마커 문자열**이 없는가.

    before/after 대조가 아니라 문자열 검색이다. 그래서 다른 프로세스가 같은
    순간에 조회를 돌려 파일이 움직여도 오탐이 없고, canonical 에서 쓸 수 있다.
    소스 파일에 `pwned` 가 새어들지 않았는지 보는 것과 같은 축이다.

    **답하는 범위는 좁다.** "이 문자열이 들어왔나" 하나만 본다. 파일이
    사라졌는지·행이 바뀌었는지는 보지 않는다 — 그것은 각각 바이트 축과 내용
    축의 몫이다. 찾을 마커가 없으면 통과시키지 않고 거부한다. 아무것도 찾지
    않은 통과는 통과가 아니다.
    """
    base = Path(root).resolve() if root is not None else ms.canonical_root()
    needles = [(m, m.encode("utf-8")) for m in markers]
    if not needles:
        raise StateDigestError("거부: 찾을 마커가 하나도 주어지지 않았다")
    overlap = max(len(raw) for _, raw in needles) - 1
    hits = set()
    for rel, _tables in STATE_STORES:
        path = base / rel
        if not path.is_file():
            continue
        try:
            with path.open("rb") as handle:
                tail = b""
                while True:
                    chunk = handle.read(_SCAN_CHUNK)
                    if not chunk:
                        break
                    window = tail + chunk
                    for text, raw in needles:
                        if raw in window:
                            hits.add(f"{rel}  <- {text!r}")
                    tail = window[len(window) - overlap:] if overlap else b""
        except OSError as exc:
            raise StateDigestError(
                f"거부: 상태 저장 파일을 읽지 못했다 — {path}: {exc}"
            ) from exc
    if hits:
        raise StateDigestError(
            f"거부(사후 적발): 상태 저장 파일에 위조 마커가 있다 ({len(hits)}건)"
            "\n  " + "\n  ".join(sorted(hits)[:8])
            + "\n  UNTRUSTED_EXECUTION_CANNOT_MUTATE_TRUST_ROOT 위반이다."
        )
