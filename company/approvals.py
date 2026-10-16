"""사람 승인 — 사안 이름이 정의되는 **한 곳**.

## 왜 한 곳이어야 하나

승인은 두 쪽이 같은 이름을 불러야 이어진다. 제안을 올리는 쪽(부서)과 문을
여는 쪽(게이트)이 각자 문자열을 들고 있으면, 한쪽에서 오타가 나거나 이름을
다듬는 순간 **승인이 있는데도 문이 열리지 않는다.** 그런 실패는 원인을 찾기
어렵다 - 어느 쪽도 틀리지 않아 보이기 때문이다.

그래서 사안 이름은 여기서만 정의하고, 부서와 게이트는 둘 다 이것을 쓴다.

## 승인이란 무엇인가

`approvals` 표에 **사람이 남긴 줄**이다. 오케스트레이터도 부서도 스스로
승인하지 않는다. 부서는 제안까지만 만들고 멈춘다
(`company/product/proposals.py`).

승인은 게이트를 대체하지 않는다. 게이트를 다 통과한 뒤에 오는 마지막 축이다.
"""

from __future__ import annotations

import sqlite3

#: 되돌리기 어렵거나, 돈이 들거나, 밖에 영향을 남기는 사안.
PRODUCTION_RELEASE = "production release"
SCALE_INVESTMENT = "scale investment"
MAJOR_PIVOT = "major pivot"
SHUT_DOWN = "shut down"
#: 검증되지 않은 제품을 실제로 만들어 시장에서 근거를 얻는 일.
#: **"검증되었다" 가 아니다** — 위험을 알고 승인한다는 뜻이다.
PRODUCT_EXPERIMENT = "product experiment"

SUBJECTS = (PRODUCTION_RELEASE, SCALE_INVESTMENT, MAJOR_PIVOT, SHUT_DOWN,
            PRODUCT_EXPERIMENT)

APPROVED = "approved"
REJECTED = "rejected"
DECISIONS = (APPROVED, REJECTED)


def latest_approval_token(conn: sqlite3.Connection, project_id: int,
                          subject: str) -> str | None:
    """이 승인 **한 줄**을 가리키는 id. 없으면 None.

    승인은 사람이 남긴 줄이고, 줄에는 id 가 있다. 그 id 를 권한의 한 성분으로
    쓰면 "이 승인으로 이미 지났다" 를 **id 로만** 말할 수 있다 — 시각도,
    문장도, 순서도 보지 않는다.

    이것이 없으면 승인은 그 프로젝트에 대해 **영구 상비 권한**이 된다:
    한 번 승인받은 프로젝트는 새 검증 주기마다 다시 물어보지 않아도 문이
    열린다 (독립 리뷰 실측 — 주기 1·2·3 모두 승인 기록 1개로 통과했다).
    """
    row = conn.execute(
        "SELECT id FROM approvals"
        " WHERE project_id = ? AND subject = ? AND decision = ?"
        " ORDER BY id DESC LIMIT 1",
        (project_id, subject, APPROVED),
    ).fetchone()
    return None if row is None else f"approval:{int(row['id'])}"


def is_approved(conn: sqlite3.Connection, project_id: int, subject: str) -> bool:
    """이 프로젝트의 이 사안에 대한 사람 승인이 있는가.

    프로젝트와 사안이 **둘 다** 맞아야 한다. 다른 프로젝트의 승인이나 다른
    사안의 승인이 문을 열면 승인은 형식이 된다.
    """
    row = conn.execute(
        "SELECT 1 FROM approvals"
        " WHERE project_id = ? AND subject = ? AND decision = ?"
        " ORDER BY id DESC LIMIT 1",
        (project_id, subject, APPROVED),
    ).fetchone()
    return row is not None
