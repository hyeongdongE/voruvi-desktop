"""비밀 정보 제거 테스트.

감사 로그는 에이전트가 실행한 모든 명령을 기록한다. 거기 토큰이 남으면
감사 로그 자체가 유출 경로가 된다.
"""

import unittest

from harness import redact

SAMPLES = [
    ("sk-ant-api03-abcdefghijklmnopqrstuvwxyz1234", "anthropic-key"),
    ("ghp_abcdefghijklmnopqrstuvwxyz1234567890", "github-token"),
    ("AKIAIOSFODNN7EXAMPLE", "aws-key"),
    ("xoxb-123456789012-abcdefghijklmno", "slack-token"),
    ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NSJ9.abcdefg", "jwt"),
]


class RedactTest(unittest.TestCase):
    def test_known_credential_formats_are_removed(self):
        for secret, kind in SAMPLES:
            with self.subTest(kind=kind):
                out = redact.redact(f"curl -H 'X: {secret}' https://api.example")
                self.assertNotIn(secret, out)
                self.assertIn(f"[REDACTED:{kind}]", out)

    def test_private_key_block_is_removed(self):
        text = (
            "-----BEGIN RSA PRIVATE KEY-----\n"
            "MIIEowIBAAKCAQEAxxxxxxxxxxxxxxxxx\n"
            "-----END RSA PRIVATE KEY-----"
        )
        out = redact.redact(text)
        self.assertNotIn("MIIEowIBAAKCAQEA", out)
        self.assertIn("[REDACTED:private-key]", out)

    def test_bearer_header_is_removed(self):
        out = redact.redact("curl -H 'Authorization: Bearer abcdef1234567890xyz'")
        self.assertNotIn("abcdef1234567890xyz", out)

    def test_url_credentials_are_removed(self):
        out = redact.redact("psql postgres://admin:hunter2@db.example/app")
        self.assertNotIn("hunter2", out)

    def test_named_assignment_keeps_name_drops_value(self):
        """이름은 남겨야 감사가 되고, 값은 지워야 안전하다."""
        out = redact.redact("export GITHUB_TOKEN=totallysecretvalue123")
        self.assertIn("GITHUB_TOKEN", out)
        self.assertNotIn("totallysecretvalue123", out)

    def test_named_flag_value_is_removed(self):
        out = redact.redact("mytool --password hunter2 --verbose")
        self.assertNotIn("hunter2", out)
        self.assertIn("--verbose", out)

    def test_ordinary_text_is_untouched(self):
        for text in [
            "python -m unittest discover -s tests -q",
            "git commit -m 'fix(auth): token refresh 경계값 처리'",
            "grep -rn 'password' docs/",
            "harness/cli.py",
        ]:
            with self.subTest(text=text):
                self.assertEqual(redact.redact(text), text)

    def test_none_passes_through(self):
        self.assertIsNone(redact.redact(None))

    def test_long_values_are_truncated(self):
        out = redact.redact("x" * (redact.MAX_VALUE_LEN + 500))
        self.assertLess(len(out), redact.MAX_VALUE_LEN + 100)
        self.assertIn("truncated", out)


class RedactStructureTest(unittest.TestCase):
    def test_nested_dict_is_cleaned(self):
        out = redact.redact_value(
            {
                "command": "export API_KEY=abcdef123456",
                "headers": {"Authorization": "Bearer abcdef1234567890"},
                "file_path": "harness/cli.py",
            }
        )
        self.assertNotIn("abcdef123456", out["command"])
        self.assertEqual(out["file_path"], "harness/cli.py")

    def test_secret_named_keys_are_dropped_entirely(self):
        out = redact.redact_value({"api_key": "anything", "token": "x", "path": "a.py"})
        self.assertEqual(out["api_key"], "[REDACTED:named-secret]")
        self.assertEqual(out["token"], "[REDACTED:named-secret]")
        self.assertEqual(out["path"], "a.py")

    def test_lists_are_cleaned(self):
        out = redact.redact_value(["ok", "ghp_abcdefghijklmnopqrstuvwxyz1234567890"])
        self.assertEqual(out[0], "ok")
        self.assertIn("[REDACTED:github-token]", out[1])

    def test_non_string_scalars_survive(self):
        out = redact.redact_value({"timeout": 30, "enabled": True, "ratio": 1.5})
        self.assertEqual(out, {"timeout": 30, "enabled": True, "ratio": 1.5})


if __name__ == "__main__":
    unittest.main()
