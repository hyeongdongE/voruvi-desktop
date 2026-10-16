"""Company Orchestrator — deterministic control plane.

## 이것은 AI Agent 가 아니다

시장 조사도, 디자인도, 코드 작성도 하지 않는다. 여기 있는 코드는 전부
"무엇이 저장돼 있는가" 를 보고 규칙대로 판정할 뿐이다. 같은 DB 상태에서는
언제 몇 번을 돌려도 같은 결론이 나온다 — 그것이 control plane 의 조건이다.

부서(Product/GTM, Design, Engineering)가 들어오면 그들은 **Artifact 를
만들어 넣을 뿐** 상태를 바꾸지 못한다. 상태를 바꾸는 통로는 이 클래스 하나다.

## Stage C1 의 역할

    프로젝트 생성 / 현재 state 조회 / Artifact 저장·조회
    필수 Artifact 확인 / Gate 실행 / State transition / Transition history 기록

## 상태를 바꾸는 유일한 경로

`transition()` 은 게이트를 먼저 돌리고, 통과했을 때만 상태를 쓴다. 게이트를
건너뛰는 우회로를 두지 않는다 — 하나라도 있으면 게이트는 권고사항이 된다.
막힌 판정도 `gate_results` 에 남는다. 무엇이 막혔는지가 통과보다 중요하다.
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from . import contracts, db, gates, state


class Orchestrator:
    """한 Company DB 위에서 도는 control plane."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # -------------------------------------------------------- 프로젝트

    def create_project(self, name: str, *, project_request: dict | None = None) -> int:
        """새 프로젝트. 항상 IDEA 에서 시작한다."""
        if not name or not name.strip():
            raise ValueError("프로젝트 이름이 비어 있다")
        if self.conn.in_transaction:
            raise TransitionConflict("Project creation requires its own transaction")
        try:
            self.conn.execute("BEGIN IMMEDIATE")
            stamp = db.now()
            cur = self.conn.execute(
                "INSERT INTO projects(name, state, si_delivery, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (name, state.INITIAL, int(project_request is not None), stamp, stamp),
            )
            project_id = int(cur.lastrowid)
            db.record_transition(
                self.conn, project_id, None, state.INITIAL, "orchestrator",
                "프로젝트 생성", to_version=0, commit=False)
            if project_request is not None:
                from .delivery_spine import store_project_request
                store_project_request(self.conn, project_id, project_request)
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise
        return project_id

    def project(self, project_id: int) -> sqlite3.Row:
        row = db.get_project(self.conn, project_id)
        if row is None:
            raise ValueError(f"project {project_id} 없음")
        return row

    def state_of(self, project_id: int) -> str:
        return self.project(project_id)["state"]

    # -------------------------------------------------------- Artifact

    def save_artifact(self, project_id: int, artifact_type: str, **body) -> dict:
        """계약을 통과한 Artifact 만 저장한다.

        검증을 저장 시점에 두는 이유: 잘못된 것이 들어오면 그 순간 막아야
        어디서 만들어졌는지 알 수 있다. 게이트에서만 걸면 한참 뒤에,
        만든 곳과 상관없는 자리에서 터진다.
        """
        self.project(project_id)  # 없는 프로젝트면 여기서 멈춘다
        payload = contracts.check(contracts.new(artifact_type, project_id, **body))
        self.conn.execute(
            "INSERT INTO artifacts"
            "(project_id, artifact_id, artifact_type, schema_version,"
            " payload, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                project_id,
                payload["artifact_id"],
                payload["artifact_type"],
                payload["schema_version"],
                json.dumps(payload, ensure_ascii=True),
                payload["created_at"],
            ),
        )
        self.conn.commit()

        if artifact_type == contracts.DECISION_RECORD:
            # 결정은 따로 색인해 둔다. 원본은 artifacts 에 그대로 있다.
            db.record_decision(
                self.conn, project_id, payload["artifact_id"],
                payload["question"], payload["decision"],
            )
        return payload

    def artifact(self, project_id: int, artifact_type: str) -> dict | None:
        """해당 타입의 **가장 최근** Artifact. 없으면 None."""
        row = self.conn.execute(
            "SELECT payload FROM artifacts"
            " WHERE project_id = ? AND artifact_type = ?"
            " ORDER BY id DESC LIMIT 1",
            (project_id, artifact_type),
        ).fetchone()
        return json.loads(row["payload"]) if row else None

    def artifacts(self, project_id: int) -> list[dict]:
        return [
            json.loads(row["payload"])
            for row in db.rows(self.conn, "artifacts", project_id)
        ]

    # ------------------------------------------------------------ Gate

    def required_for(self, to_state: str) -> tuple[str, ...]:
        return gates.required_for(to_state)

    def missing_artifacts(self, project_id: int, to_state: str) -> list[str]:
        """넘어가기 위해 아직 없는 Artifact 타입."""
        return [
            artifact_type
            for artifact_type in self.required_for(to_state)
            if self.artifact(project_id, artifact_type) is None
        ]

    def evaluate(self, project_id: int, to_state: str) -> gates.GateResult:
        """판정만 한다. 기록도 상태 변경도 하지 않는다."""
        return gates.evaluate(self.conn, project_id, to_state)

    # ------------------------------------------------------ Transition

    def transition(
        self,
        project_id: int,
        to_state: str,
        actor: str = "orchestrator",
        note: str | None = None,
        *, expected_state: str | None = None,
        expected_version: int | None = None,
        request_id: str | None = None,
    ) -> str:
        """게이트를 통과했을 때만 상태를 바꾼다.

        막히면 `GateError` 를 던지고 상태는 그대로다. 통과와 실패 **둘 다**
        gate_results 에 남는다.
        """
        if request_id is not None and not re.fullmatch(
                r"[A-Za-z0-9_-]{16,128}", request_id):
            raise ValueError("request_id must be a 16–128 character stable token")
        if expected_version is not None and (
                isinstance(expected_version, bool)
                or not isinstance(expected_version, int)
                or expected_version < 0):
            raise ValueError("expected_version must be a nonnegative integer")
        if self.conn.in_transaction:
            raise TransitionConflict("Company transition requires its own transaction")
        self._fault("before_begin")
        harness_guard = None
        try:
            # Hold an independent Harness writer reservation through the
            # Company COMMIT. ATTACH + BEGIN IMMEDIATE alone does not reserve
            # Harness in SQLite; the separate lease does, without writing
            # Harness data or moving canonical ownership between stores.
            if gates.si_harness_required(self.conn, project_id, to_state):
                main = next((row[2] for row in self.conn.execute("PRAGMA database_list")
                             if row[1] == "main"), "")
                if not main:
                    raise TransitionConflict("SI delivery requires a durable Company DB")
                harness_path = Path(main).resolve().parent / "harness.db"
                if harness_path.is_file():
                    harness_guard = sqlite3.connect(harness_path, timeout=5)
                    harness_guard.execute("BEGIN IMMEDIATE")
            # All canonical prerequisites and mutations share this one SQLite
            # writer.  No Provider, network call, or second DB writer runs here.
            self.conn.execute("BEGIN IMMEDIATE")
            if request_id is not None:
                prior = self.conn.execute(
                    "SELECT * FROM project_transitions WHERE project_id=?"
                    " AND request_id=?", (project_id, request_id)).fetchone()
                if prior is not None:
                    if (prior["to_state"] != to_state or prior["actor"] != actor
                            or prior["note"] != note
                            or (expected_state is not None and
                                prior["from_state"] != expected_state)
                            or (expected_version is not None and
                                prior["from_version"] != expected_version)):
                        raise TransitionConflict("request_id belongs to another transition")
                    self.conn.rollback()
                    return to_state
            project = self.project(project_id)
            from_state = str(project["state"])
            version = int(project["state_version"])
            if ((expected_state is not None and from_state != expected_state)
                    or (expected_version is not None and version != expected_version)):
                raise TransitionConflict("stale Project state/version")
            self._fault("after_precondition")
            result = gates.evaluate(self.conn, project_id, to_state)
            gate_id = db.record_gate_result(
                self.conn, project_id, result.from_state, to_state,
                result.ok, result.reasons, basis=result.evidence,
                project_version=version, commit=False)
            self._fault("after_gate_record")
            if not result.ok:
                # A blocked request has no transition; retain its Gate audit
                # row, as the existing Company contract requires.
                self.conn.commit()
                raise GateError(result)
            authority_id = None
            used_for = gates.CONSUMES.get((from_state, to_state))
            if used_for is not None:
                pair = gates.authority_of(self.conn, project_id,
                                          from_state, to_state)
                if pair is None:
                    raise TransitionConflict("Gate passed without required Authority")
                authority_id = db.record_authority(
                    self.conn, project_id, from_state, to_state, pair,
                    commit=False)
            self._fault("after_authority_receipt")
            changed = self.conn.execute(
                "UPDATE projects SET state=?, state_version=state_version+1,"
                " updated_at=? WHERE id=? AND state=? AND state_version=?",
                (to_state, db.now(), project_id, from_state, version),
            ).rowcount
            if changed != 1:
                raise TransitionConflict("Project changed before transition mutation")
            self._fault("after_project_update")
            self._fault("before_transition_event")
            db.record_transition(
                self.conn, project_id, from_state, to_state, actor, note,
                from_version=version, to_version=version + 1,
                gate_result_id=gate_id, authority_receipt_id=authority_id,
                request_id=request_id, commit=False)
            self._fault("after_transition_event")
            self._fault("before_commit")
            self.conn.commit()
        except BaseException:
            if self.conn.in_transaction:
                self.conn.rollback()
            raise
        finally:
            if harness_guard is not None:
                harness_guard.rollback()
                harness_guard.close()
        self._fault("after_commit_before_return")
        return to_state

    def _fault(self, point: str) -> None:
        """No-op boundary for deterministic transaction crash fixtures."""

    def history(self, project_id: int) -> list[sqlite3.Row]:
        return db.rows(self.conn, "project_transitions", project_id)

    def gate_history(self, project_id: int) -> list[sqlite3.Row]:
        return db.rows(self.conn, "gate_results", project_id)


class GateError(gates.GateError):
    """전이가 게이트에 막혔다. 판정 내용을 그대로 들고 다닌다."""

    def __init__(self, result: gates.GateResult) -> None:
        super().__init__(result.report())
        self.result = result


class TransitionConflict(ValueError):
    """A stale or conflicting Company transition was not committed."""
