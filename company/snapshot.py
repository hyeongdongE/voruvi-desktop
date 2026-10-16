"""Company 상태 스냅샷 — 다른 PC 에서 이어가기 위한 이식 수단.

## 왜 DB 를 git 에 넣지 않았나

`_workspace/harness.db` 는 git 이 추적한다. 그런데 하네스 지문
(`harness/fingerprint.py`)은 **추적 중인 파일 전부**를 읽는다. 실측:

    지문 계산 -> harness.db 에 한 줄 -> 지문이 바뀐다
    그 줄을 지워도 지문은 돌아오지 않는다 (SQLite 페이지가 재사용된다)

즉 추적되는 상태 DB 는 **자기가 쓸 때마다 자기 지문을 무효로 만든다.**
`harness test run` 이 결과를 기록하는 순간 그 기록이 STALE 이 되고,
`harness complete` 는 영원히 막힌다. 실제로 이 저장소에서 Company 를 돌려
보다가 그 증상을 만났다.

`_workspace/company.db` 를 같은 방식으로 추적하면 같은 함정에 들어간다.
그래서 **DB 는 계속 무시하고, 대신 스냅샷을 남긴다.**

## 스냅샷이 나은 점

- **텍스트다.** diff 가 읽히고 충돌이 병합 가능하다. 바이너리 DB 는 둘 다 안 된다.
- **원할 때만 쓴다.** 실행 중에는 워크트리가 조용하므로 엔지니어링 지문이
  흔들리지 않는다. 체크포인트를 만들 때 한 번 내보내면 된다.
- **재생성할 수 없는 것만 담는다.** 프로젝트·전이·산출물·게이트 판정·부서
  실행·승인·결정. 캐시나 임시 출력은 애초에 Company DB 에 없다.

## 무엇을 담지 않나

`meta` 의 스키마 판번호는 담되 복원 시 참고만 한다. 스냅샷을 만든 판보다
지금 스키마가 낮으면 복원을 거부한다 — 모르는 칸을 조용히 버리면 그때부터
스냅샷은 백업이 아니다.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from . import db

#: 스냅샷 형식 판번호. 담는 표가 바뀌면 올린다.
FORMAT_VERSION = 2

#: 재생성할 수 없는 표. 순서가 곧 복원 순서다 (외래 키를 지키려면 부모부터).
TABLES = (
    "projects",
    "artifacts",
    "gate_results",
    #: 권한 영수증. **여기 없으면 export -> restore 가 소진을
    #: 지운다** — 같은 권한 쌍이 다시 전이를 연다 (독립 리뷰 실측).
    "authority_receipts",
    "project_transitions",
    "department_runs",
    "approvals",
    "decisions",
)

#: 기본 저장 위치. `_workspace/` 는 무시되므로 추적되는 곳에 둔다.
DEFAULT_NAME = "snapshot.json"


class SnapshotError(RuntimeError):
    """스냅샷을 읽거나 복원할 수 없다."""


def default_path(root: Path | None = None) -> Path:
    return (root or db.project_root()) / "company" / DEFAULT_NAME


def dump(conn: sqlite3.Connection) -> dict:
    """DB 를 그대로 옮긴 dict. 해석하지 않는다."""
    return {
        "format_version": FORMAT_VERSION,
        "schema_version": db.SCHEMA_VERSION,
        "tables": {
            table: [dict(row) for row in conn.execute(
                f"SELECT * FROM {table} ORDER BY id")]  # noqa: S608
            for table in TABLES
        },
    }


def export(conn: sqlite3.Connection, path: Path | None = None,
           root: Path | None = None) -> Path:
    """스냅샷을 파일로 쓴다. DB 는 건드리지 않는다.

    ASCII 로 쓴다 — 어느 로케일에서 열어도 같은 바이트다 (C6.5 이전에
    하네스 훅에서 같은 이유로 겪은 문제다).
    """
    target = Path(path) if path is not None else default_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(dump(conn), ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return target


def load(path: Path) -> dict:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise SnapshotError(f"스냅샷을 읽을 수 없다: {exc}") from exc
    if payload.get("format_version") != FORMAT_VERSION:
        raise SnapshotError(
            f"스냅샷 형식이 다르다: {payload.get('format_version')!r}"
            f" != {FORMAT_VERSION}"
        )
    if int(payload.get("schema_version", 0)) > db.SCHEMA_VERSION:
        raise SnapshotError(
            f"스냅샷이 더 새로운 스키마(v{payload['schema_version']})다. "
            f"지금은 v{db.SCHEMA_VERSION} 이라 모르는 칸을 버리게 된다"
        )
    return payload


def restore(conn: sqlite3.Connection, path: Path) -> dict[str, int]:
    """빈 DB 에 스냅샷을 되돌린다. 표별로 되돌린 줄 수를 알려준다.

    **비어 있지 않으면 거부한다.** 이미 있는 것 위에 덮으면 무엇이 스냅샷에서
    왔고 무엇이 원래 있었는지 알 수 없게 된다. 합치는 일은 사람이 정할 문제다.
    """
    payload = load(path)

    existing = [
        table for table in TABLES
        if conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()  # noqa: S608
    ]
    if existing:
        raise SnapshotError(
            f"비어 있지 않은 DB 에는 복원하지 않는다 (내용이 있는 표: {existing})"
        )

    restored: dict[str, int] = {}
    for table in TABLES:
        rows = payload["tables"].get(table) or []
        restored[table] = len(rows)
        for row in rows:
            columns = ", ".join(row)
            marks = ", ".join("?" for _ in row)
            conn.execute(
                f"INSERT INTO {table}({columns}) VALUES ({marks})",  # noqa: S608
                tuple(row.values()),
            )
    conn.commit()
    return restored
