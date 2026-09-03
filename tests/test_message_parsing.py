from email import policy
from email.parser import BytesParser
import unittest

from mail_receiver.message_parsing import (
    DefaultMessageParser,
    MessageContext,
    email_record_from_message,
    extract_body_text,
    message_has_to_recipient,
    EmailRecord,
    extract_verification_code,
    VerificationCode,
)


class MessageParsingTests(unittest.TestCase):
    def _code(
        self,
        subject: str,
        body: str,
        sender: str = "sender@example.com",
        recipients: str = "user@example.com",
    ) -> VerificationCode:
        return extract_verification_code(
            EmailRecord(
                account_email="user@example.com",
                mailbox="INBOX",
                uid="1",
                uidvalidity="1",
                message_id=None,
                subject=subject,
                sender=sender,
                recipients=recipients,
                sent_at=None,
                body_preview=body,
                raw_message=b"",
                raw_message_complete=True,
            )
        )

    def test_empty_content(self) -> None:
        result = self._code("", "")
        self.assertEqual(result.code, "")
        self.assertEqual(result.source, "未找到可读内容")
        self.assertEqual(result.confidence, "none")

    def test_keyword_numeric_code(self) -> None:
        result = self._code("Verification code", "Use 123456")
        self.assertEqual(result.code, "123456")
        self.assertEqual(result.source, "关键词附近")
        self.assertEqual(result.confidence, "high")

    def test_address_digits_are_ignored(self) -> None:
        self.assertEqual(
            self._code(
                "Notice",
                "Nothing useful",
                "sender123456@example.com",
                "recipient123456@example.com",
            ).code,
            "",
        )

    def test_xai_three_three_code_preserves_separator(self) -> None:
        self.assertEqual(
            self._code(
                "xAI verification code", "AB1- CD2", "noreply@x.ai"
            ).code,
            "AB1-CD2",
        )

    def test_xai_keyword_code_accepts_non_three_three_format(self) -> None:
        self.assertEqual(
            self._code(
                "xAI verification code", ": ABCDEFGH", "noreply@x.ai"
            ).code,
            "ABCDEFGH",
        )

    def test_code_before_keyword(self) -> None:
        result = self._code("123456 verification code", "")
        self.assertEqual(result.code, "123456")
        self.assertEqual(result.source, "关键词附近")
        self.assertEqual(result.confidence, "high")

    def test_body_fallback(self) -> None:
        result = self._code("Notice", "Your number is 987654")
        self.assertEqual(result.code, "987654")
        self.assertEqual(result.source, "正文数字")
        self.assertEqual(result.confidence, "medium")

    def test_unrecognized_content(self) -> None:
        result = self._code("Notice", "Nothing useful")
        self.assertEqual(result.code, "")
        self.assertEqual(result.source, "未识别验证码")
        self.assertEqual(result.confidence, "none")

    def test_to_recipient_matching_uses_exact_case_insensitive_addresses(self) -> None:
        raw = (
            b'To: Example User <other@example.com>, '
            b'Alias <PLEASANTPACKEY4209+B@OUTLOOK.COM>\r\n'
            b'Cc: PleasantPackey4209+c@outlook.com\r\n'
            b'\r\nBody'
        )
        message = BytesParser(policy=policy.default).parsebytes(raw)

        self.assertTrue(
            message_has_to_recipient(
                message,
                "pleasantpackey4209+b@outlook.com",
            )
        )
        self.assertFalse(
            message_has_to_recipient(
                message,
                "pleasantpackey4209+c@outlook.com",
            )
        )

    def test_to_recipient_matching_rejects_substrings_and_cc_only_addresses(self) -> None:
        raw = (
            b'To: PleasantPackey4209+b-extra@outlook.com\r\n'
            b'Cc: PleasantPackey4209+b@outlook.com\r\n'
            b'Bcc: PleasantPackey4209+b@outlook.com\r\n'
            b'\r\nBody'
        )
        message = BytesParser(policy=policy.default).parsebytes(raw)

        self.assertFalse(
            message_has_to_recipient(
                message,
                "PleasantPackey4209+b@outlook.com",
            )
        )

    def test_default_parser_builds_email_record_from_raw_bytes(self) -> None:
        raw = (
            b"Message-ID: <abc@example>\r\n"
            b"Date: Sat, 04 Jul 2026 12:00:00 +0000\r\n"
            b"From: sender@example.com\r\n"
            b"To: user@outlook.com\r\n"
            b"Subject: Hello\r\n"
            b"\r\n"
            b"Body"
        )

        record = DefaultMessageParser().parse(
            raw,
            MessageContext(
                account_email="user@outlook.com",
                mailbox="INBOX",
                uid="7",
                uidvalidity="9",
                raw_message_complete=False,
            ),
        )

        self.assertEqual(record.message_id, "<abc@example>")
        self.assertEqual(record.subject, "Hello")
        self.assertEqual(record.body_preview, "Body")
        self.assertEqual(record.uid, "7")
        self.assertEqual(record.uidvalidity, "9")
        self.assertFalse(record.raw_message_complete)

    def test_email_record_from_message_remains_available_as_focused_helper(self) -> None:
        raw = b"Subject: Helper\r\n\r\nBody text"
        message = BytesParser(policy=policy.default).parsebytes(raw)

        record = email_record_from_message(
            account_email="user@outlook.com",
            mailbox="INBOX",
            uid="42",
            uidvalidity="12345",
            message=message,
            raw_message=raw,
        )

        self.assertEqual(record.subject, "Helper")
        self.assertEqual(record.body_preview, "Body text")

    def test_extract_body_prefers_non_empty_plain_text(self) -> None:
        raw = (
            b"Content-Type: multipart/alternative; boundary=x\r\n"
            b"\r\n"
            b"--x\r\n"
            b"Content-Type: text/html; charset=utf-8\r\n"
            b"\r\n"
            b"<b>html</b>\r\n"
            b"--x\r\n"
            b"Content-Type: text/plain; charset=utf-8\r\n"
            b"\r\n"
            b"plain\r\n"
            b"--x--\r\n"
        )
        message = BytesParser(policy=policy.default).parsebytes(raw)

        self.assertEqual(extract_body_text(message), "plain")

    def test_extract_body_uses_html_when_plain_text_is_empty(self) -> None:
        raw = (
            b"Content-Type: multipart/alternative; boundary=x\r\n"
            b"\r\n"
            b"--x\r\n"
            b"Content-Type: text/plain; charset=utf-8\r\n"
            b"\r\n"
            b"   \r\n"
            b"--x\r\n"
            b"Content-Type: text/html; charset=utf-8\r\n"
            b"\r\n"
            b"<p>HTML fallback body</p>\r\n"
            b"--x--\r\n"
        )
        message = BytesParser(policy=policy.default).parsebytes(raw)

        self.assertEqual(extract_body_text(message), "HTML fallback body")

    def test_extract_body_excludes_attached_message_contents(self) -> None:
        raw = (
            b"Content-Type: multipart/mixed; boundary=outer\r\n"
            b"\r\n"
            b"--outer\r\n"
            b"Content-Type: text/plain; charset=utf-8\r\n"
            b"\r\n"
            b"Primary body\r\n"
            b"--outer\r\n"
            b"Content-Type: message/rfc822\r\n"
            b'Content-Disposition: attachment; filename="forwarded.eml"\r\n'
            b"\r\n"
            b"From: sender@example.com\r\n"
            b"Content-Type: text/plain; charset=utf-8\r\n"
            b"\r\n"
            b"ATTACHED SECRET\r\n"
            b"--outer--\r\n"
        )
        message = BytesParser(policy=policy.default).parsebytes(raw)

        self.assertEqual(extract_body_text(message), "Primary body")

    def test_extract_body_decodes_unknown_charset_as_utf8(self) -> None:
        raw = (
            b"Content-Type: text/plain; charset=x-fixture-unknown\r\n"
            b"Content-Transfer-Encoding: 8bit\r\n"
            b"\r\n"
            + "Verification code: 你好 654321\r\n".encode("utf-8")
        )
        message = BytesParser(policy=policy.default).parsebytes(raw)

        self.assertEqual(extract_body_text(message), "Verification code: 你好 654321")


if __name__ == "__main__":
    unittest.main()
