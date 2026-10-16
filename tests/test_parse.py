import unittest

from commitmsg.parse import FORM, Header, HeaderError, parse_header


class ParseHeaderTest(unittest.TestCase):
    def test_with_scope(self):
        self.assertEqual(
            parse_header("feat(harness): 루프 추가"),
            Header("feat", "harness", "루프 추가"),
        )

    def test_without_scope(self):
        header = parse_header("chore: 정리")
        self.assertIsNone(header.scope)
        self.assertEqual(header.subject, "정리")

    def test_subject_may_contain_colon(self):
        header = parse_header("docs: README: 사용법 추가")
        self.assertEqual(header.subject, "README: 사용법 추가")


class ParseHeaderFailureTest(unittest.TestCase):
    """실패 케이스 — 예외가 '무엇이 왜 틀렸는지' 알려주는지 확인한다."""

    def assertRejects(self, line: str, *expected_fragments: str):
        with self.assertRaises(HeaderError) as ctx:
            parse_header(line)
        message = str(ctx.exception)
        self.assertIn(FORM, message, "기대 형식이 메시지에 없다")
        for fragment in expected_fragments:
            self.assertIn(fragment, message)

    def test_empty_string(self):
        self.assertRejects("", "비어 있다")

    def test_whitespace_only(self):
        self.assertRejects("   ", "비어 있다")

    def test_missing_colon(self):
        self.assertRejects("커밋 메시지입니다", "콜론")

    def test_empty_subject(self):
        self.assertRejects("feat: ", "subject")

    def test_uppercase_type(self):
        self.assertRejects("FEAT: 추가", "형식이 아니다")

    def test_message_includes_the_offending_input(self):
        with self.assertRaises(HeaderError) as ctx:
            parse_header("망가진 입력")
        self.assertIn("망가진 입력", str(ctx.exception))

    def test_header_error_is_a_value_error(self):
        """기존에 ValueError 를 잡던 호출부가 깨지지 않아야 한다."""
        self.assertTrue(issubclass(HeaderError, ValueError))


if __name__ == "__main__":
    unittest.main()
