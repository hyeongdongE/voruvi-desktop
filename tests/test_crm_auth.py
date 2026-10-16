"""Project #3 계정 기반 — 가입·로그인·비밀번호·가입 시각·사용자별 격리.

task #25~#30 을 하나씩 확인한다. 절 제목이 곧 acceptance criterion 이다.

정상 입력만 넣은 테스트는 구현이 틀려도 통과한다. 특히 격리는 **한 군데만
막혀 있으면 격리가 아니므로**, 고객·프로젝트·견적·상태·납기·메모 갈래를 하나
빠짐없이 `doors()` 표에 모아 같은 판정을 돌린다. 새 동작이 생기면 그 표에 한
줄이 늘어나야 한다.

`crm` 에 삭제 동작은 없다 (Project #2 의 Feature 일곱 개에 없다). 그래서
'남의 자료 삭제' 는 확인할 대상이 아니라 **아직 존재하지 않는 문**이다.
삭제가 생기는 순간 `doors()` 에 줄을 더해야 한다.
"""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import crm
from crm import auth, db


#: "인자를 안 넘겼다" 와 "빈 값을 넘겼다" 를 가르는 표식.
_KEEP = object()


class AuthCase(unittest.TestCase):
    """계정 하나. 여기서는 저장 형식이 관심사라 반복 횟수를 기본값으로 둔다."""

    EMAIL = "owner@example.com"
    PASSWORD = "corr3ct-horse"

    def setUp(self) -> None:
        self.conn = db.memory()
        self.addCleanup(self.conn.close)

    def signup(self, email=_KEEP, password=_KEEP, **kwargs) -> int:
        # 기본값을 `or` 로 채우면 ""/None 을 넣은 테스트가 조용히 기본값으로
        # 바뀌어 아무것도 확인하지 못한다. 그래서 표식을 따로 둔다.
        return crm.register(
            self.conn,
            self.EMAIL if email is _KEEP else email,
            self.PASSWORD if password is _KEEP else password, **kwargs)

    def stored(self, email=_KEEP) -> sqlite3.Row:
        return auth.user_by_email(
            self.conn, self.EMAIL if email is _KEEP else email)


# ===== task #25: 이메일과 비밀번호로 가입하고 로그인과 로그아웃을 할 수 있다


class SignupTest(AuthCase):
    def test_an_account_is_created_and_can_be_found_by_email(self):
        user_id = self.signup()
        self.assertEqual(self.stored()["id"], user_id)
        self.assertEqual(self.stored()["email"], self.EMAIL)

    def test_the_email_is_normalised_so_case_is_not_a_second_account(self):
        user_id = self.signup(email="  Owner@Example.COM  ")
        self.assertEqual(self.stored()["id"], user_id)
        token = crm.login(self.conn, "OWNER@example.com", self.PASSWORD)
        self.assertEqual(crm.current_user(self.conn, token)["id"], user_id)

    def test_the_same_email_cannot_be_taken_twice(self):
        self.signup()
        for again in (self.EMAIL, "OWNER@EXAMPLE.COM"):
            with self.subTest(email=again):
                with self.assertRaises(crm.CrmError) as ctx:
                    self.signup(email=again, password="another-pass1")
                self.assertIn("이미 가입된 이메일", str(ctx.exception))
        self.assertEqual(
            len(list(self.conn.execute("SELECT id FROM users"))), 1)

    def test_an_empty_or_malformed_email_is_refused(self):
        for value in ("", "   ", None, "owner", "owner@", "@example.com",
                      "owner@example", "own er@example.com",
                      "a@b@example.com"):
            with self.subTest(email=value):
                with self.assertRaises(crm.CrmError) as ctx:
                    self.signup(email=value)
                self.assertIn("이메일", str(ctx.exception))
        self.assertEqual(list(self.conn.execute("SELECT id FROM users")), [])

    def test_an_empty_or_short_password_is_refused(self):
        for value in ("", "       ", "short7c", None, 12345678):
            with self.subTest(password=value):
                with self.assertRaises(crm.CrmError) as ctx:
                    self.signup(password=value)
                self.assertIn("비밀번호", str(ctx.exception))
        self.assertEqual(list(self.conn.execute("SELECT id FROM users")), [])

    def test_the_refusal_says_the_length_but_never_the_password(self):
        with self.assertRaises(crm.CrmError) as ctx:
            self.signup(password="s3cret")
        message = str(ctx.exception)
        self.assertIn("6 자", message)
        self.assertIn(str(crm.MIN_PASSWORD_LENGTH), message)
        self.assertNotIn("s3cret", message)


class LoginLogoutTest(AuthCase):
    def test_login_hands_out_a_token_that_reaches_the_data(self):
        self.signup()
        token = crm.login(self.conn, self.EMAIL, self.PASSWORD)
        self.assertIsInstance(token, str)
        self.assertGreaterEqual(len(token), 32)
        crm.add_client(self.conn, token, "김의뢰", "010-0000-0000")
        self.assertEqual(len(crm.clients(self.conn, token)), 1)

    def test_two_logins_are_two_different_sessions(self):
        user_id = self.signup()
        first = crm.login(self.conn, self.EMAIL, self.PASSWORD)
        second = crm.login(self.conn, self.EMAIL, self.PASSWORD)
        self.assertNotEqual(first, second)
        self.assertEqual(len(auth.sessions(self.conn, user_id)), 2)

    def test_logout_closes_only_that_session(self):
        user_id = self.signup()
        phone = crm.login(self.conn, self.EMAIL, self.PASSWORD)
        laptop = crm.login(self.conn, self.EMAIL, self.PASSWORD)
        crm.logout(self.conn, phone)

        self.assertEqual(len(auth.sessions(self.conn, user_id)), 1)
        self.assertEqual(crm.current_user(self.conn, laptop)["id"], user_id)
        with self.assertRaises(crm.CrmError) as ctx:
            crm.current_user(self.conn, phone)
        self.assertIn("로그아웃", str(ctx.exception))

    def test_logging_out_twice_says_so(self):
        self.signup()
        token = crm.login(self.conn, self.EMAIL, self.PASSWORD)
        crm.logout(self.conn, token)
        with self.assertRaises(crm.CrmError):
            crm.logout(self.conn, token)

    def test_an_unknown_email_or_a_wrong_password_is_refused(self):
        self.signup()
        cases = {
            "없는 계정": ("nobody@example.com", self.PASSWORD),
            "틀린 비밀번호": (self.EMAIL, "corr3ct-horsE"),
            "빈 비밀번호": (self.EMAIL, ""),
            "비슷한 비밀번호": (self.EMAIL, self.PASSWORD + "!"),
        }
        for label, (email, password) in cases.items():
            with self.subTest(case=label):
                with self.assertRaises(crm.CrmError):
                    crm.login(self.conn, email, password)
        self.assertEqual(list(self.conn.execute("SELECT * FROM sessions")), [])

    def test_the_refusal_does_not_say_whether_the_account_exists(self):
        self.signup()
        with self.assertRaises(crm.CrmError) as wrong:
            crm.login(self.conn, self.EMAIL, "wrong-password")
        with self.assertRaises(crm.CrmError) as unknown:
            crm.login(self.conn, "nobody@example.com", self.PASSWORD)
        self.assertEqual(
            str(wrong.exception).replace(self.EMAIL, "?"),
            str(unknown.exception).replace("nobody@example.com", "?"))

    def test_the_session_row_never_holds_the_token_itself(self):
        self.signup()
        token = crm.login(self.conn, self.EMAIL, self.PASSWORD)
        row = self.conn.execute("SELECT * FROM sessions").fetchone()
        self.assertNotIn(token, [str(value) for value in tuple(row)])
        self.assertEqual(
            row["token_hash"],
            hashlib.sha256(token.encode("utf-8")).hexdigest())

    def test_an_expired_session_is_refused_with_its_expiry(self):
        self.signup()
        token = crm.login(self.conn, self.EMAIL, self.PASSWORD)
        gone = (datetime.now(timezone.utc) - timedelta(hours=1)) \
            .replace(microsecond=0).isoformat()
        self.conn.execute("UPDATE sessions SET expires_at = ?", (gone,))
        self.conn.commit()
        with self.assertRaises(crm.CrmError) as ctx:
            crm.clients(self.conn, token)
        self.assertIn("만료", str(ctx.exception))
        self.assertIn(gone, str(ctx.exception))

    def test_a_session_cannot_be_asked_to_live_forever(self):
        self.signup()
        for ttl in (0, -1, True):
            with self.subTest(ttl=ttl):
                with self.assertRaises(crm.CrmError):
                    crm.login(self.conn, self.EMAIL, self.PASSWORD,
                              ttl_hours=ttl)


# ===== task #26: 비밀번호는 평문으로 저장되지 않고 틀린 비밀번호로는 안 된다


class PasswordStorageTest(AuthCase):
    def test_no_stored_column_holds_the_password(self):
        self.signup()
        row = self.stored()
        for key in row.keys():
            with self.subTest(column=key):
                self.assertNotIn(self.PASSWORD, str(row[key]))

    def test_what_is_stored_is_a_pbkdf2_digest_with_its_parameters(self):
        self.signup()
        row = self.stored()
        self.assertEqual(row["algorithm"], crm.ALGORITHM)
        self.assertEqual(row["iterations"], crm.ITERATIONS)
        self.assertEqual(len(bytes.fromhex(row["password_hash"])),
                         auth.DKLEN)
        self.assertGreaterEqual(len(bytes.fromhex(row["salt"])), 16)
        # 저장된 salt·반복 횟수로 다시 계산하면 저장된 다이제스트가 나온다.
        _, digest, _ = auth.hash_password(
            self.PASSWORD, salt=row["salt"], iterations=row["iterations"])
        self.assertEqual(digest, row["password_hash"])

    def test_the_same_password_is_stored_differently_for_two_accounts(self):
        self.signup(email="a@example.com")
        self.signup(email="b@example.com")
        first = self.stored("a@example.com")
        second = self.stored("b@example.com")
        self.assertNotEqual(first["salt"], second["salt"])
        self.assertNotEqual(first["password_hash"], second["password_hash"])

    def test_a_wrong_password_never_verifies(self):
        self.signup()
        row = self.stored()
        for wrong in (self.PASSWORD.upper(), self.PASSWORD + " ",
                      " " + self.PASSWORD, self.PASSWORD[:-1], "", None,
                      row["password_hash"]):
            with self.subTest(password=wrong):
                self.assertFalse(auth.verify_password(
                    wrong, row["salt"], row["password_hash"],
                    row["iterations"]))
        self.assertTrue(auth.verify_password(
            self.PASSWORD, row["salt"], row["password_hash"],
            row["iterations"]))

    def test_an_account_stays_usable_after_the_cost_is_raised(self):
        """반복 횟수를 행에 적어 두는 이유. 옛 계정도 그대로 로그인된다."""
        self.signup(email="old@example.com", iterations=1_000)
        self.signup(email="new@example.com", iterations=crm.ITERATIONS)
        self.assertEqual(self.stored("old@example.com")["iterations"], 1_000)
        for email in ("old@example.com", "new@example.com"):
            with self.subTest(email=email):
                token = crm.login(self.conn, email, self.PASSWORD)
                self.assertEqual(crm.current_user(self.conn, token)["email"],
                                 email)

    def test_a_nonsense_cost_is_refused(self):
        for rounds in (0, -1, "많이", 1.5):
            with self.subTest(iterations=rounds):
                with self.assertRaises(crm.CrmError):
                    auth.hash_password(self.PASSWORD, iterations=rounds)


# ===== task #27: 가입 시각이 남아 가입 이후 경과 기간을 셀 수 있다


class SignupTimeTest(AuthCase):
    """가입 시각과 경과 기간.

    ## 왜 시각을 고정하고 도는가

    "가입 당일은 0" 은 실행 시각에 따라 갈리면 안 되는 성질인데, 시계를 그냥
    두면 **테스트가 도는 시각의 시간대 때문에** 통과한다. run#76 이 그랬다 —
    KST 13:42(=UTC 04:42) 라 로컬 날짜와 UTC 날짜가 같아서, 두 시계를 섞어 빼는
    구현이 초록불을 받았다. 그래서 여기서는 가입 시각의 **시각 부분**을 이른
    새벽·늦은 밤 UTC 로 고정하고, 로컬 달력이 UTC 와 어긋난 지역까지 흉내 내
    돈다.
    """

    #: 로컬 달력이 UTC 와 갈리는 시각들. 15:30Z 는 UTC+9 에서 이미 다음 날
    #: 00:30 이고, 00:30Z 는 UTC-5 에서 아직 전날 19:30 이다.
    UTC_TIMES_OF_DAY = ("00:00:00", "00:30:00", "12:00:00", "15:30:00",
                        "23:59:00")

    #: 여기서 관심사는 시계뿐이라 반복 횟수를 낮춰 둔다. 저장 형식은
    #: `PasswordStorageTest` 가 기본값으로 따로 붙들고 있다.
    FAST = 1_000

    def signup_at(self, stamp: str) -> str:
        """`stamp` 를 가입 시각으로 못박고 가입시킨 뒤 토큰을 돌려준다."""
        with mock.patch.object(db, "now", lambda: stamp):
            self.signup(iterations=self.FAST)
        self.assertEqual(self.stored()["created_at"], stamp)
        return crm.login(self.conn, self.EMAIL, self.PASSWORD)

    def test_the_signup_time_is_stored_as_an_utc_timestamp(self):
        before = datetime.now(timezone.utc).replace(microsecond=0)
        self.signup()
        stamp = self.stored()["created_at"]
        parsed = datetime.fromisoformat(stamp)
        self.assertIsNotNone(parsed.tzinfo)
        self.assertGreaterEqual(parsed, before - timedelta(seconds=1))
        self.assertLessEqual(parsed, before + timedelta(minutes=5))

    def test_the_elapsed_days_are_counted_from_that_time(self):
        self.signup()
        token = crm.login(self.conn, self.EMAIL, self.PASSWORD)
        signed_up = crm.signed_up_at(self.conn, token)
        self.assertEqual(signed_up, self.stored()["created_at"])

        start = date.fromisoformat(signed_up[:10])
        for days in (0, 1, 30, 365):
            with self.subTest(days=days):
                later = (start + timedelta(days=days)).isoformat()
                self.assertEqual(
                    crm.days_since_signup(self.conn, token, later), days)

    def test_today_is_the_default_reference_day(self):
        """기준일을 안 넘기면 오늘이고, 가입 당일은 어느 시각에 가입했든 0 이다.

        날짜는 실제 UTC 오늘로 두고 **시각만** 고정한다. 그래야 "오늘 가입했다"
        는 전제가 유지된 채로, 로컬 달력이 UTC 와 하루 어긋나는 시각대(00:30Z,
        15:30Z, 23:59Z)를 전부 지나간다.
        """
        for clock in self.UTC_TIMES_OF_DAY:
            with self.subTest(utc_time=clock):
                self.setUp()
                utc_date = datetime.now(timezone.utc).date().isoformat()
                token = self.signup_at(f"{utc_date}T{clock}+00:00")
                self.assertEqual(crm.days_since_signup(self.conn, token), 0)

    def test_the_default_reference_day_does_not_read_the_local_calendar(self):
        """로컬 달력이 UTC 와 어긋나 있어도 답이 흔들리지 않는다.

        `db.today()` 를 하루 앞뒤로 흔들어 UTC+9 지역(로컬이 하루 앞섬)과 UTC
        오프셋이 음수인 지역(로컬이 하루 뒤짐)을 흉내 낸다. 경과 기간이 로컬
        시계를 읽고 있으면 전자는 1 이 나오고 후자는 '가입 전' 예외로 죽는다.
        `db.today()` 자체는 납기용이라 그대로 둔 채, 이 계산만 UTC 를 본다는
        것을 못박는 판정이다.
        """
        utc_date = date(2026, 8, 20)
        offsets = {"UTC-5 (로컬이 하루 뒤짐)": -1, "UTC": 0,
                   "UTC+9 (로컬이 하루 앞섬)": +1}
        for clock in self.UTC_TIMES_OF_DAY:
            for label, shift in offsets.items():
                with self.subTest(utc_time=clock, local=label):
                    self.setUp()
                    token = self.signup_at(f"{utc_date.isoformat()}T{clock}+00:00")
                    local = (utc_date + timedelta(days=shift)).isoformat()
                    with mock.patch.object(db, "utc_today",
                                           lambda: utc_date.isoformat()),                             mock.patch.object(db, "today", lambda: local):
                        self.assertEqual(
                            crm.days_since_signup(self.conn, token), 0)

    def test_the_default_clock_is_the_utc_calendar(self):
        """`db.utc_today()` 는 UTC 달력의 오늘이다 — 경과 기간의 기준일 출처."""
        before = datetime.now(timezone.utc).date()
        value = db.utc_today()
        after = datetime.now(timezone.utc).date()
        self.assertIn(date.fromisoformat(value), {before, after})

    def test_the_due_date_clock_stays_local(self):
        """납기는 로컬 달력이 맞다. 경과 기간을 고치면서 같이 옮기지 마라."""
        self.assertEqual(db.today(), date.today().isoformat())

    def test_a_day_before_the_signup_is_refused(self):
        self.signup()
        token = crm.login(self.conn, self.EMAIL, self.PASSWORD)
        start = date.fromisoformat(crm.signed_up_at(self.conn, token)[:10])
        with self.assertRaises(crm.CrmError) as ctx:
            crm.days_since_signup(
                self.conn, token, (start - timedelta(days=1)).isoformat())
        self.assertIn("가입 전", str(ctx.exception))

    def test_a_malformed_reference_day_is_refused(self):
        self.signup()
        token = crm.login(self.conn, self.EMAIL, self.PASSWORD)
        with self.assertRaises(crm.CrmError) as ctx:
            crm.days_since_signup(self.conn, token, "지난달")
        self.assertIn("YYYY-MM-DD", str(ctx.exception))


# ===== task #28~#29: 자기 자료만 보고 고친다 / 남의 식별자는 열리지 않는다


class TwoUserCase(unittest.TestCase):
    """사용자 둘. 각각 고객 하나·프로젝트 하나·메모 하나를 갖는다.

    여기서 확인하는 것은 소유권이지 저장 형식이 아니므로 반복 횟수를 낮춰
    둔다. 낮출 수 있다는 것 자체가 "반복 횟수는 계정 행에 적힌다" 의 결과다
    (`PasswordStorageTest` 가 기본값을 따로 붙들고 있다).
    """

    FAST = 1_000
    PASSWORD = "shared-pass1"

    def setUp(self) -> None:
        self.conn = db.memory()
        self.addCleanup(self.conn.close)
        self.a = self.account("a@example.com")
        self.b = self.account("b@example.com")

        self.a_client = crm.add_client(self.conn, self.a, "A 고객", "010-1")
        self.a_project = crm.add_project(
            self.conn, self.a, self.a_client, "A 프로젝트", "2026-08-01")
        crm.set_quote(self.conn, self.a, self.a_project, 1_000_000)
        crm.add_note(self.conn, self.a, self.a_project, "A 메모")

        self.b_client = crm.add_client(self.conn, self.b, "B 고객", "010-2")
        self.b_project = crm.add_project(
            self.conn, self.b, self.b_client, "B 프로젝트")

    def account(self, email: str) -> str:
        crm.register(self.conn, email, self.PASSWORD, iterations=self.FAST)
        return crm.login(self.conn, email, self.PASSWORD)


class OwnDataTest(TwoUserCase):
    def test_each_user_lists_only_their_own_clients(self):
        self.assertEqual([row["name"] for row
                          in crm.clients(self.conn, self.a)], ["A 고객"])
        self.assertEqual([row["name"] for row
                          in crm.clients(self.conn, self.b)], ["B 고객"])

    def test_a_keyword_search_does_not_reach_across_users(self):
        self.assertEqual(crm.clients(self.conn, self.b, "A 고객"), [])
        self.assertEqual(crm.clients(self.conn, self.b, "010-1"), [])
        self.assertEqual(len(crm.clients(self.conn, self.a, "010-1")), 1)

    def test_each_user_lists_only_their_own_projects(self):
        self.assertEqual([row["id"] for row
                          in crm.projects(self.conn, self.a)],
                         [self.a_project])
        self.assertEqual([row["id"] for row
                          in crm.projects(self.conn, self.b)],
                         [self.b_project])

    def test_history_and_notes_stay_with_their_owner(self):
        self.assertEqual(
            len(crm.quote_history(self.conn, self.a, self.a_project)), 1)
        self.assertEqual(
            len(crm.notes(self.conn, self.a, self.a_project)), 1)
        self.assertEqual(
            crm.quote_history(self.conn, self.b, self.b_project), [])
        self.assertEqual(crm.notes(self.conn, self.b, self.b_project), [])

    def test_the_dashboard_counts_only_the_callers_own_work(self):
        mine = crm.dashboard(self.conn, self.a, "2026-08-20")
        theirs = crm.dashboard(self.conn, self.b, "2026-08-20")
        self.assertEqual(
            (mine.active_projects, mine.quoted_total, mine.overdue),
            (1, 1_000_000, 1))
        self.assertEqual(
            (theirs.active_projects, theirs.quoted_total, theirs.overdue),
            (1, 0, 0))

    def test_overdue_and_due_soon_do_not_leak_across_users(self):
        crm.set_due_date(self.conn, self.b, self.b_project, "2026-08-22")
        self.assertEqual([row["id"] for row
                          in crm.overdue(self.conn, self.a, "2026-08-20")],
                         [self.a_project])
        self.assertEqual(crm.overdue(self.conn, self.b, "2026-08-20"), [])
        self.assertEqual([row["id"] for row
                          in crm.due_soon(self.conn, self.b, "2026-08-20")],
                         [self.b_project])
        self.assertEqual(crm.due_soon(self.conn, self.a, "2026-08-20"), [])

    def test_a_user_can_still_do_everything_with_their_own_data(self):
        """격리가 자기 자료까지 막으면 그것은 격리가 아니라 고장이다."""
        crm.set_status(self.conn, self.b, self.b_project, crm.QUOTED)
        crm.set_quote(self.conn, self.b, self.b_project, 700_000)
        crm.set_due_date(self.conn, self.b, self.b_project, "2026-09-01")
        crm.add_note(self.conn, self.b, self.b_project, "B 메모")
        row = crm.project(self.conn, self.b, self.b_project)
        self.assertEqual((row["status"], row["quote"], row["due_date"]),
                         (crm.QUOTED, 700_000, "2026-09-01"))
        self.assertEqual(
            [r["body"] for r in crm.notes(self.conn, self.b, self.b_project)],
            ["B 메모"])
        self.assertEqual(
            len(crm.status_history(self.conn, self.b, self.b_project)), 2)


class OtherUsersIdentifierTest(TwoUserCase):
    """식별자를 직접 지정해도 열리지 않는다 (task #29).

    화면에서 안 보여 주는 것으로는 충족되지 않는다. 여기서는 B 가 A 의 번호를
    **알고 있다고 가정하고** 여섯 갈래 문을 전부 두드린다.
    """

    def doors(self) -> dict:
        cid, pid = self.a_client, self.a_project
        return {
            "고객 조회": lambda t: crm.client(self.conn, t, cid),
            "고객별 프로젝트 조회":
                lambda t: crm.projects(self.conn, t, cid),
            "고객에 프로젝트 추가":
                lambda t: crm.add_project(self.conn, t, cid, "훔친 일"),
            "프로젝트 조회": lambda t: crm.project(self.conn, t, pid),
            "견적 수정": lambda t: crm.set_quote(self.conn, t, pid, 1),
            "견적 이력 조회": lambda t: crm.quote_history(self.conn, t, pid),
            "상태 변경":
                lambda t: crm.set_status(self.conn, t, pid, crm.QUOTED),
            "상태 이력 조회": lambda t: crm.status_history(self.conn, t, pid),
            "납기 변경":
                lambda t: crm.set_due_date(self.conn, t, pid, "2026-12-31"),
            "메모 추가": lambda t: crm.add_note(self.conn, t, pid, "훔친 메모"),
            "메모 조회": lambda t: crm.notes(self.conn, t, pid),
        }

    def test_every_door_is_shut_for_someone_elses_identifier(self):
        for label, door in self.doors().items():
            with self.subTest(door=label):
                with self.assertRaises(crm.CrmError) as ctx:
                    door(self.b)
                message = str(ctx.exception)
                self.assertRegex(
                    message, rf"(고객|프로젝트) {self.a_client}|"
                             rf"(고객|프로젝트) {self.a_project}")

    def test_the_same_doors_open_for_their_owner(self):
        """거절이 '남의 것' 때문인지 '원래 안 되는 것' 때문인지 가른다."""
        for label, door in self.doors().items():
            with self.subTest(door=label):
                door(self.a)

    def test_a_refused_attempt_changes_nothing(self):
        for door in self.doors().values():
            with self.assertRaises(crm.CrmError):
                door(self.b)
        row = crm.project(self.conn, self.a, self.a_project)
        self.assertEqual(
            (row["status"], row["quote"], row["due_date"]),
            (crm.INQUIRY, 1_000_000, "2026-08-01"))
        self.assertEqual(len(crm.notes(self.conn, self.a, self.a_project)), 1)
        self.assertEqual(
            len(crm.projects(self.conn, self.a, self.a_client)), 1)
        self.assertEqual(len(crm.projects(self.conn, self.b)), 1)

    def test_the_refusal_reads_the_same_as_a_number_that_never_existed(self):
        with self.assertRaises(crm.CrmError) as theirs:
            crm.project(self.conn, self.b, self.a_project)
        with self.assertRaises(crm.CrmError) as missing:
            crm.project(self.conn, self.b, 99_999)
        self.assertEqual(
            str(theirs.exception).replace(str(self.a_project), "?"),
            str(missing.exception).replace("99999", "?"))

    def test_a_stolen_identifier_is_not_reachable_through_the_database(self):
        """소유권이 질의에 들어 있는지 직접 본다."""
        rows = list(self.conn.execute(
            "SELECT id, user_id FROM projects ORDER BY id"))
        owners = {row["id"]: row["user_id"] for row in rows}
        self.assertEqual(len(set(owners.values())), 2)
        self.assertNotEqual(owners[self.a_project], owners[self.b_project])
        self.assertEqual(
            owners[self.a_project],
            crm.current_user(self.conn, self.a)["id"])


# ===== task #30: 로그인하지 않은 요청은 자료에 닿지 못한다


class NoSessionTest(TwoUserCase):
    """웹 계층은 이 `CrmError` 를 잡아 로그인 화면으로 보낸다 (task #34~).

    도메인이 지는 몫은 "닿지 못한다" 까지다. 여기서 확인하는 것도 그것이다.
    """

    def bad_tokens(self) -> dict:
        logged_out = self.account("gone@example.com")
        crm.logout(self.conn, logged_out)
        return {
            "토큰 없음": None,
            "빈 문자열": "",
            "공백": "   ",
            "문자열이 아님": 12345,
            "지어낸 토큰": "not-a-real-token",
            "로그아웃된 토큰": logged_out,
        }

    def doors(self) -> dict:
        pid, cid = self.a_project, self.a_client
        return {
            "고객 목록": lambda t: crm.clients(self.conn, t),
            "고객 등록": lambda t: crm.add_client(self.conn, t, "x", "010-9"),
            "고객 조회": lambda t: crm.client(self.conn, t, cid),
            "프로젝트 목록": lambda t: crm.projects(self.conn, t),
            "프로젝트 등록":
                lambda t: crm.add_project(self.conn, t, cid, "무단"),
            "프로젝트 조회": lambda t: crm.project(self.conn, t, pid),
            "견적 수정": lambda t: crm.set_quote(self.conn, t, pid, 1),
            "견적 이력": lambda t: crm.quote_history(self.conn, t, pid),
            "상태 변경":
                lambda t: crm.set_status(self.conn, t, pid, crm.QUOTED),
            "상태 이력": lambda t: crm.status_history(self.conn, t, pid),
            "납기 변경":
                lambda t: crm.set_due_date(self.conn, t, pid, "2026-12-31"),
            "납기 지남": lambda t: crm.overdue(self.conn, t),
            "납기 임박": lambda t: crm.due_soon(self.conn, t),
            "메모 추가": lambda t: crm.add_note(self.conn, t, pid, "무단"),
            "메모 조회": lambda t: crm.notes(self.conn, t, pid),
            "대시보드": lambda t: crm.dashboard(self.conn, t),
            "가입 시각": lambda t: crm.signed_up_at(self.conn, t),
            "가입 후 경과": lambda t: crm.days_since_signup(self.conn, t),
        }

    def test_no_door_opens_without_a_valid_session(self):
        for name, token in self.bad_tokens().items():
            for label, door in self.doors().items():
                with self.subTest(token=name, door=label):
                    with self.assertRaises(crm.CrmError):
                        door(token)

    def test_a_missing_token_says_to_log_in(self):
        for token in (None, "", "   "):
            with self.subTest(token=token):
                with self.assertRaises(crm.CrmError) as ctx:
                    crm.clients(self.conn, token)
                self.assertIn("로그인", str(ctx.exception))

    def test_an_unauthenticated_write_leaves_no_trace(self):
        before = list(self.conn.execute("SELECT COUNT(*) c FROM clients"))[0]
        with self.assertRaises(crm.CrmError):
            crm.add_client(self.conn, None, "무단 고객", "010-9")
        with self.assertRaises(crm.CrmError):
            crm.add_note(self.conn, "지어낸 토큰", self.a_project, "무단 메모")
        after = list(self.conn.execute("SELECT COUNT(*) c FROM clients"))[0]
        self.assertEqual(after["c"], before["c"])
        self.assertEqual(len(crm.notes(self.conn, self.a, self.a_project)), 1)


# ===== 이미 있는 crm.db 파일을 열었을 때 (Project #2 -> #3 마이그레이션)


class LegacyDatabaseTest(unittest.TestCase):
    """Project #2 스키마에는 `user_id` 가 없다. 열었을 때 죽지 않아야 한다.

    여기서는 메모리가 아니라 **파일**을 만든다. 실제로 겪는 상황이 "쓰던
    `crm.db` 를 새 코드로 여는 것" 이고, 그 경로가 `db.connect` 다.
    """

    LEGACY = """
    CREATE TABLE clients (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
        contact TEXT NOT NULL, memo TEXT, created_at TEXT NOT NULL);
    CREATE TABLE projects (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id INTEGER NOT NULL REFERENCES clients(id),
        title TEXT NOT NULL, status TEXT NOT NULL, quote INTEGER,
        due_date TEXT, created_at TEXT NOT NULL);
    """
    STAMP = "2026-01-01T00:00:00+00:00"

    def setUp(self) -> None:
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        old = sqlite3.connect(db.db_path(self.root))
        old.executescript(self.LEGACY)
        old.execute(
            "INSERT INTO clients(name, contact, memo, created_at)"
            " VALUES ('옛 고객','010-0','', ?)", (self.STAMP,))
        old.execute(
            "INSERT INTO projects(client_id, title, status, quote, due_date,"
            " created_at) VALUES (1,'옛 일','문의',500000,'2026-08-01',?)",
            (self.STAMP,))
        old.commit()
        old.close()

    def open(self) -> sqlite3.Connection:
        conn = db.connect(self.root)
        self.addCleanup(conn.close)
        return conn

    def account(self, conn, email="new@example.com") -> tuple[int, str]:
        user_id = crm.register(conn, email, "shared-pass1", iterations=1_000)
        return user_id, crm.login(conn, email, "shared-pass1")

    def test_opening_an_old_file_adds_the_ownership_columns(self):
        conn = self.open()
        for table in ("clients", "projects"):
            with self.subTest(table=table):
                columns = {row["name"] for row
                           in conn.execute(f"PRAGMA table_info({table})")}
                self.assertIn("user_id", columns)
        self.assertEqual(db.migrate(conn), [])  # 두 번째부터는 할 일이 없다

    def test_migrate_reports_only_what_it_actually_changed(self):
        raw = sqlite3.connect(":memory:")
        self.addCleanup(raw.close)
        raw.row_factory = sqlite3.Row
        raw.executescript(self.LEGACY)
        self.assertEqual(sorted(db.migrate(raw)),
                         ["clients.user_id", "projects.user_id"])
        self.assertEqual(db.migrate(raw), [])

    def test_rows_without_an_owner_are_visible_to_nobody(self):
        conn = self.open()
        _, token = self.account(conn)
        self.assertEqual(crm.clients(conn, token), [])
        self.assertEqual(crm.projects(conn, token), [])
        with self.assertRaises(crm.CrmError):
            crm.project(conn, token, 1)
        self.assertEqual(crm.dashboard(conn, token, "2026-08-20"),
                         crm.Dashboard(0, 0, 0, 0))

    def test_the_old_owner_can_claim_them_after_signing_up(self):
        conn = self.open()
        user_id, token = self.account(conn)
        self.assertEqual(db.adopt_orphans(conn, user_id), 2)

        self.assertEqual([row["name"] for row in crm.clients(conn, token)],
                         ["옛 고객"])
        self.assertEqual(crm.project(conn, token, 1)["quote"], 500_000)
        self.assertEqual(crm.project(conn, token, 1)["created_at"],
                         self.STAMP)
        self.assertEqual(db.adopt_orphans(conn, user_id), 0)

    def test_claiming_never_takes_a_row_that_already_has_an_owner(self):
        conn = self.open()
        _, mine = self.account(conn, "one@example.com")
        crm.add_client(conn, mine, "내 고객", "010-1")
        stranger, theirs = self.account(conn, "two@example.com")

        self.assertEqual(db.adopt_orphans(conn, stranger), 2)
        self.assertEqual([row["name"] for row in crm.clients(conn, mine)],
                         ["내 고객"])
        self.assertEqual(sorted(row["name"] for row
                                in crm.clients(conn, theirs)), ["옛 고객"])

    def test_claiming_for_an_unknown_account_is_refused(self):
        conn = self.open()
        with self.assertRaises(crm.CrmError) as ctx:
            db.adopt_orphans(conn, 404)
        self.assertIn("404", str(ctx.exception))
        self.assertEqual(
            conn.execute("SELECT COUNT(*) c FROM clients"
                         " WHERE user_id IS NULL").fetchone()["c"], 1)


if __name__ == "__main__":
    unittest.main()
