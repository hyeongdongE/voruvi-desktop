"""Project #2 CRM — ProductSpec 의 Feature 일곱 개를 하나씩 확인한다.

각 절의 제목이 곧 acceptance criterion 이다. 정상 입력만 넣은 테스트는 구현이
틀려도 통과하므로, 절마다 **막혀야 하는 입력**을 함께 넣는다.

## Project #3 에서 무엇이 바뀌었나

동작 함수가 `(conn, token, ...)` 을 받게 됐다 (task #25~#30). 그래서 호출에
토큰이 하나씩 끼었고 `setUp` 이 계정을 하나 만든다. **확인하는 규칙과 단언은
그대로다** — 상태 전이, 견적 이력, 납기 계산, 대시보드 집계는 주인이
생겼다고 달라지지 않아야 한다. 이 파일이 그것을 붙들고 있다.

계정·세션·소유권 자체는 `tests/test_crm_auth.py` 가 본다.
"""

from __future__ import annotations

import unittest

import crm
from crm import db


class CrmCase(unittest.TestCase):
    EMAIL = "owner@example.com"
    PASSWORD = "corr3ct-horse"

    def setUp(self) -> None:
        self.conn = db.memory()
        self.addCleanup(self.conn.close)
        crm.register(self.conn, self.EMAIL, self.PASSWORD)
        self.token = crm.login(self.conn, self.EMAIL, self.PASSWORD)
        self.client_id = crm.add_client(
            self.conn, self.token, "김의뢰", "010-0000-0000")

    def project(self, title="브랜드 페이지", due=None) -> int:
        return crm.add_project(
            self.conn, self.token, self.client_id, title, due)


# ===== f-client: 이름과 연락처만으로 고객을 등록하고 목록에서 다시 찾을 수 있다


class ClientTest(CrmCase):
    def test_name_and_contact_are_enough(self):
        found = crm.clients(self.conn, self.token)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["name"], "김의뢰")
        self.assertEqual(found[0]["contact"], "010-0000-0000")

    def test_a_client_can_be_found_again_by_keyword(self):
        crm.add_client(self.conn, self.token, "박대표", "park@example.com")
        by_name = crm.clients(self.conn, self.token, "박")
        by_contact = crm.clients(self.conn, self.token, "example.com")
        self.assertEqual([row["name"] for row in by_name], ["박대표"])
        self.assertEqual([row["name"] for row in by_contact], ["박대표"])

    def test_a_client_without_a_name_is_refused(self):
        with self.assertRaises(crm.CrmError) as ctx:
            crm.add_client(self.conn, self.token, "   ", "010-1111-1111")
        self.assertIn("이름", str(ctx.exception))

    def test_a_client_without_contact_is_refused(self):
        with self.assertRaises(crm.CrmError) as ctx:
            crm.add_client(self.conn, self.token, "이사장", "")
        self.assertIn("연락처", str(ctx.exception))
        self.assertIn("이사장", str(ctx.exception))

    def test_an_unknown_client_says_which_one(self):
        with self.assertRaises(crm.CrmError) as ctx:
            crm.client(self.conn, self.token, 999)
        self.assertIn("999", str(ctx.exception))


# ===== f-project: 고객에 연결된 프로젝트를 만들고 그 고객 것만 모아 볼 수 있다


class ProjectTest(CrmCase):
    def test_a_project_belongs_to_a_client(self):
        pid = self.project()
        row = crm.project(self.conn, self.token, pid)
        self.assertEqual(row["client_id"], self.client_id)
        self.assertEqual(row["status"], crm.INQUIRY)

    def test_projects_can_be_narrowed_to_one_client(self):
        other = crm.add_client(
            self.conn, self.token, "최고객", "choi@example.com")
        mine = self.project("내 일")
        crm.add_project(self.conn, self.token, other, "남의 일")
        self.assertEqual(
            [row["id"] for row
             in crm.projects(self.conn, self.token, self.client_id)],
            [mine])
        self.assertEqual(len(crm.projects(self.conn, self.token)), 2)

    def test_a_project_without_a_client_is_refused(self):
        with self.assertRaises(crm.CrmError) as ctx:
            crm.add_project(self.conn, self.token, 999, "떠 있는 일")
        self.assertIn("999", str(ctx.exception))

    def test_a_project_without_a_title_is_refused(self):
        with self.assertRaises(crm.CrmError):
            crm.add_project(self.conn, self.token, self.client_id, "  ")

    def test_a_malformed_due_date_is_refused_at_creation(self):
        with self.assertRaises(crm.CrmError) as ctx:
            crm.add_project(
                self.conn, self.token, self.client_id, "일", "2026/09/01")
        self.assertIn("YYYY-MM-DD", str(ctx.exception))


# ===== f-quote: 견적 금액을 적고 나중에 고쳐도 이전 값이 남는다


class QuoteTest(CrmCase):
    def test_the_current_amount_is_on_the_project(self):
        pid = self.project()
        crm.set_quote(self.conn, self.token, pid, 1_500_000)
        self.assertEqual(
            crm.project(self.conn, self.token, pid)["quote"], 1_500_000)

    def test_an_earlier_amount_survives_a_change(self):
        pid = self.project()
        crm.set_quote(self.conn, self.token, pid, 1_500_000, note="첫 제안")
        crm.set_quote(self.conn, self.token, pid, 1_200_000, note="조정")
        history = crm.quote_history(self.conn, self.token, pid)
        self.assertEqual([row["amount"] for row in history],
                         [1_500_000, 1_200_000])
        self.assertEqual(history[0]["note"], "첫 제안")
        self.assertEqual(
            crm.project(self.conn, self.token, pid)["quote"], 1_200_000)

    def test_a_negative_amount_is_refused(self):
        pid = self.project()
        with self.assertRaises(crm.CrmError) as ctx:
            crm.set_quote(self.conn, self.token, pid, -1)
        self.assertIn("음수", str(ctx.exception))

    def test_a_non_integer_amount_is_refused(self):
        pid = self.project()
        for value in ("1500000", 1500000.5, True, None):
            with self.subTest(value=value):
                with self.assertRaises(crm.CrmError):
                    crm.set_quote(self.conn, self.token, pid, value)

    def test_quoting_an_unknown_project_is_refused(self):
        with self.assertRaises(crm.CrmError):
            crm.set_quote(self.conn, self.token, 999, 100)


# ===== f-status: 정해진 단계 안에서만 바꾸고 바뀐 이력이 남는다


class StatusTest(CrmCase):
    def test_the_first_history_row_is_the_creation(self):
        pid = self.project()
        history = crm.status_history(self.conn, self.token, pid)
        self.assertEqual(len(history), 1)
        self.assertIsNone(history[0]["from_status"])
        self.assertEqual(history[0]["to_status"], crm.INQUIRY)

    def test_a_declared_step_is_allowed_and_recorded(self):
        pid = self.project()
        crm.set_status(self.conn, self.token, pid, crm.QUOTED)
        crm.set_status(self.conn, self.token, pid, crm.IN_PROGRESS)
        self.assertEqual(crm.project(self.conn, self.token, pid)["status"],
                         crm.IN_PROGRESS)
        self.assertEqual(
            [(row["from_status"], row["to_status"])
             for row in crm.status_history(self.conn, self.token, pid)],
            [(None, crm.INQUIRY), (crm.INQUIRY, crm.QUOTED),
             (crm.QUOTED, crm.IN_PROGRESS)])

    def test_skipping_a_step_is_refused(self):
        pid = self.project()
        with self.assertRaises(crm.CrmError) as ctx:
            crm.set_status(self.conn, self.token, pid, crm.DELIVERED)
        self.assertIn(crm.QUOTED, str(ctx.exception))
        self.assertEqual(crm.project(self.conn, self.token, pid)["status"],
                         crm.INQUIRY)

    def test_an_unknown_status_is_refused(self):
        pid = self.project()
        with self.assertRaises(crm.CrmError) as ctx:
            crm.set_status(self.conn, self.token, pid, "대기중")
        self.assertIn("알 수 없는 상태", str(ctx.exception))

    def test_a_finished_project_cannot_move(self):
        pid = self.project()
        for step in (crm.QUOTED, crm.IN_PROGRESS, crm.DELIVERED, crm.CLOSED):
            crm.set_status(self.conn, self.token, pid, step)
        with self.assertRaises(crm.CrmError) as ctx:
            crm.set_status(self.conn, self.token, pid, crm.IN_PROGRESS)
        self.assertIn("끝난 상태", str(ctx.exception))

    def test_moving_to_the_same_status_is_refused(self):
        pid = self.project()
        with self.assertRaises(crm.CrmError):
            crm.set_status(self.conn, self.token, pid, crm.INQUIRY)

    def test_cancelling_is_possible_before_delivery(self):
        pid = self.project()
        crm.set_status(self.conn, self.token, pid, crm.CANCELLED)
        self.assertEqual(crm.project(self.conn, self.token, pid)["status"],
                         crm.CANCELLED)


# ===== f-due: 납기일을 정하고 지난 것과 임박한 것을 가려낼 수 있다


class DueDateTest(CrmCase):
    def test_overdue_is_measured_against_a_given_day(self):
        late = self.project("지난 일", "2026-08-01")
        self.project("나중 일", "2026-12-01")
        self.assertEqual(
            [row["id"] for row
             in crm.overdue(self.conn, self.token, "2026-08-20")], [late])

    def test_due_soon_covers_the_window_and_excludes_the_past(self):
        soon = self.project("임박", "2026-08-25")
        self.project("한참 뒤", "2026-10-01")
        self.project("이미 지남", "2026-08-01")
        self.assertEqual(
            [row["id"] for row
             in crm.due_soon(self.conn, self.token, "2026-08-20")], [soon])

    def test_a_finished_project_is_not_overdue(self):
        pid = self.project("끝난 일", "2026-08-01")
        for step in (crm.QUOTED, crm.IN_PROGRESS, crm.CANCELLED):
            crm.set_status(self.conn, self.token, pid, step)
        self.assertEqual(crm.overdue(self.conn, self.token, "2026-08-20"), [])

    def test_a_project_without_a_due_date_is_in_neither_list(self):
        self.project("날짜 없음")
        self.assertEqual(crm.overdue(self.conn, self.token, "2026-08-20"), [])
        self.assertEqual(crm.due_soon(self.conn, self.token, "2026-08-20"), [])

    def test_a_malformed_date_is_refused(self):
        pid = self.project()
        with self.assertRaises(crm.CrmError) as ctx:
            crm.set_due_date(self.conn, self.token, pid, "다음 주")
        self.assertIn("YYYY-MM-DD", str(ctx.exception))

    def test_the_window_cannot_be_negative(self):
        with self.assertRaises(crm.CrmError):
            crm.due_soon(self.conn, self.token, "2026-08-20", within_days=-1)


# ===== f-note: 메모를 시간순으로 남기고 다시 읽을 수 있다


class NoteTest(CrmCase):
    def test_notes_come_back_in_the_order_they_were_written(self):
        pid = self.project()
        for body in ("전화: 예산 확인", "회의: 범위 축소", "메일: 일정 확정"):
            crm.add_note(self.conn, self.token, pid, body)
        self.assertEqual(
            [row["body"] for row in crm.notes(self.conn, self.token, pid)],
            ["전화: 예산 확인", "회의: 범위 축소", "메일: 일정 확정"])

    def test_notes_stay_with_their_own_project(self):
        first, second = self.project("A"), self.project("B")
        crm.add_note(self.conn, self.token, first, "A 메모")
        crm.add_note(self.conn, self.token, second, "B 메모")
        self.assertEqual(
            [row["body"] for row in crm.notes(self.conn, self.token, first)],
            ["A 메모"])

    def test_an_empty_note_is_refused(self):
        pid = self.project()
        with self.assertRaises(crm.CrmError):
            crm.add_note(self.conn, self.token, pid, "   ")

    def test_a_note_on_an_unknown_project_is_refused(self):
        with self.assertRaises(crm.CrmError):
            crm.add_note(self.conn, self.token, 999, "메모")


# ===== f-dashboard: 진행 중 수·견적 합계·지난 납기를 한 번에 본다


class DashboardTest(CrmCase):
    def test_it_counts_only_what_is_stored(self):
        empty = crm.dashboard(self.conn, self.token, "2026-08-20")
        self.assertEqual(
            (empty.active_projects, empty.quoted_total, empty.overdue,
             empty.due_soon), (0, 0, 0, 0))

    def test_it_sums_active_quotes_and_flags_dates(self):
        late = self.project("지난 일", "2026-08-01")
        soon = self.project("임박한 일", "2026-08-22")
        crm.set_quote(self.conn, self.token, late, 1_000_000)
        crm.set_quote(self.conn, self.token, soon, 500_000)

        view = crm.dashboard(self.conn, self.token, "2026-08-20")
        self.assertEqual(view.active_projects, 2)
        self.assertEqual(view.quoted_total, 1_500_000)
        self.assertEqual(view.overdue, 1)
        self.assertEqual(view.due_soon, 1)
        self.assertIn("1,500,000", view.render())

    def test_finished_projects_leave_the_dashboard(self):
        pid = self.project("끝낼 일", "2026-08-01")
        crm.set_quote(self.conn, self.token, pid, 900_000)
        for step in (crm.QUOTED, crm.IN_PROGRESS, crm.DELIVERED, crm.CLOSED):
            crm.set_status(self.conn, self.token, pid, step)
        view = crm.dashboard(self.conn, self.token, "2026-08-20")
        self.assertEqual(
            (view.active_projects, view.quoted_total, view.overdue), (0, 0, 0))

    def test_a_malformed_reference_day_is_refused(self):
        with self.assertRaises(crm.CrmError):
            crm.dashboard(self.conn, self.token, "어제")


if __name__ == "__main__":
    unittest.main()
