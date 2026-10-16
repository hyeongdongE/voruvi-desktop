import unittest

from commitmsg.format import format_from, format_header
from commitmsg.parse import Header, HeaderError, parse_header


class FormatHeaderTest(unittest.TestCase):
    def test_with_scope(self):
        self.assertEqual(
            format_header("feat", "루프 추가", "harness"), "feat(harness): 루프 추가"
        )

    def test_without_scope(self):
        self.assertEqual(format_header("chore", "정리"), "chore: 정리")

    def test_empty_scope_is_treated_as_absent(self):
        self.assertEqual(format_header("chore", "정리", ""), "chore: 정리")


class RoundTripTest(unittest.TestCase):
    """조립한 문자열을 다시 파싱하면 같은 값이 나와야 한다.

    이 불변식은 한 번 깨진 적이 있다: 정규식이 `$` 로 끝나 후행 개행을 흘려보냈고,
    format_header('feat', '추가\\n') 가 만든 문자열이 subject='추가' 로 되읽혔다.
    그래서 아래 CASES 는 정상 문자열만이 아니라 깨질 만한 입력을 함께 넣는다.
    """

    CASES = [
        ("feat", "루프 추가", "harness"),
        ("fix", "경계값 처리", None),
        ("docs", "README: 사용법 추가", None),
        ("refactor", "정리", "commitmsg"),
        ("feat", "  앞뒤 공백  ", None),      # 공백이 잘리면 안 된다
        ("fix", "괄호 (있음) 포함", "a-b"),
        ("chore", "이모지 🚀 포함", None),
    ]

    #: round-trip 이 불가능하므로 조립 단계에서 거부해야 하는 subject 들
    UNREPRESENTABLE = ["추가\n", "추가\n둘째 줄", "\n", "첫 줄\r\n둘째 줄"]

    def test_unrepresentable_subjects_are_rejected_not_silently_altered(self):
        for subject in self.UNREPRESENTABLE:
            with self.subTest(subject=subject):
                with self.assertRaises(HeaderError):
                    format_header("feat", subject)

    def test_format_then_parse_returns_input(self):
        for type_, subject, scope in self.CASES:
            with self.subTest(type=type_, scope=scope):
                header = parse_header(format_header(type_, subject, scope))
                self.assertEqual(header, Header(type_, scope or None, subject))

    def test_parse_then_format_returns_original_line(self):
        for line in ["feat(harness): 루프 추가", "chore: 정리"]:
            with self.subTest(line=line):
                self.assertEqual(format_from(parse_header(line)), line)


class FormatValidationTest(unittest.TestCase):
    """조립 단계에서 막지 않으면 파싱 불가능한 헤더가 밖으로 나간다."""

    def test_rejects_empty_subject(self):
        with self.assertRaises(HeaderError):
            format_header("feat", "")

    def test_rejects_uppercase_type(self):
        with self.assertRaises(HeaderError):
            format_header("FEAT", "추가")

    def test_rejects_scope_containing_parens(self):
        with self.assertRaises(HeaderError):
            format_header("feat", "추가", "a(b)")

    def test_rejects_newline_in_subject(self):
        with self.assertRaises(HeaderError):
            format_header("feat", "첫 줄\n둘째 줄")


if __name__ == "__main__":
    unittest.main()
