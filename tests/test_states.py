"""상태 기계 자체의 규칙 테스트 (DB 없이)."""

import unittest

from harness import states


class StateMachineTest(unittest.TestCase):
    def test_all_eight_states_exist(self):
        self.assertEqual(
            set(states.ALL),
            {
                "PLANNED", "READY", "RUNNING", "VERIFYING",
                "REVIEWING", "FAILED", "BLOCKED", "COMPLETED",
            },
        )

    def test_every_state_has_transition_table_and_hint(self):
        for status in states.ALL:
            self.assertIn(status, states.ALLOWED, status)
            self.assertIn(status, states.NEXT_ACTION, status)

    def test_happy_path(self):
        path = [
            states.PLANNED, states.READY, states.RUNNING,
            states.VERIFYING, states.REVIEWING, states.COMPLETED,
        ]
        for frm, to in zip(path, path[1:]):
            self.assertTrue(states.can(frm, to), f"{frm} → {to}")

    def test_completed_is_terminal(self):
        self.assertEqual(states.ALLOWED[states.COMPLETED], frozenset())
        for target in states.ALL:
            self.assertFalse(states.can(states.COMPLETED, target))

    def test_cannot_skip_verification(self):
        """구현하자마자 완료로 넘어가는 경로가 있으면 안 된다."""
        self.assertFalse(states.can(states.RUNNING, states.COMPLETED))
        self.assertFalse(states.can(states.RUNNING, states.REVIEWING))
        self.assertFalse(states.can(states.READY, states.COMPLETED))
        self.assertFalse(states.can(states.VERIFYING, states.COMPLETED))
        self.assertFalse(states.can(states.PLANNED, states.RUNNING))

    def test_failed_returns_to_ready_not_to_running(self):
        self.assertTrue(states.can(states.FAILED, states.READY))
        self.assertFalse(states.can(states.FAILED, states.RUNNING))

    def test_blocked_reachable_from_every_non_terminal_state(self):
        for status in states.ALL:
            if status in states.TERMINAL or status == states.BLOCKED:
                continue
            self.assertTrue(states.can(status, states.BLOCKED), status)

    def test_check_raises_on_illegal(self):
        with self.assertRaises(states.TransitionError):
            states.check(states.PLANNED, states.COMPLETED)

    def test_check_raises_on_self_transition(self):
        with self.assertRaises(states.TransitionError):
            states.check(states.READY, states.READY)

    def test_check_raises_on_unknown_state(self):
        with self.assertRaises(states.TransitionError):
            states.check("DONE", states.READY)
        with self.assertRaises(states.TransitionError):
            states.check(states.READY, "DONE")

    def test_check_passes_on_legal(self):
        states.check(states.REVIEWING, states.FAILED)  # 예외가 없으면 통과


if __name__ == "__main__":
    unittest.main()
