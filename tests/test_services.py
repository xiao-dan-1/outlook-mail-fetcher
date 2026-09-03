from __future__ import annotations

import unittest

from mail_receiver.accounts import Account
from mail_receiver.message_parsing import EmailRecord
from mail_receiver.services import (
    AccountNotFoundError,
    MailService,
    ServiceConfig,
    payload_bool,
    payload_int,
    WEB_DEFAULT_OTP_LIMIT,
)
from mail_receiver.oauth import DEFAULT_SCOPE, TOKEN_ENDPOINT


def make_account(email: str) -> Account:
    return Account(
        email=email,
        client_id="client-id",
        refresh_token="refresh-token",
        source_line=1,
    )


def make_record(email: str) -> EmailRecord:
    return EmailRecord(
        account_email=email,
        mailbox="INBOX",
        uid="1",
        uidvalidity="1",
        message_id="<1@example.com>",
        subject="Code 123456",
        sender="sender@example.com",
        recipients=email,
        sent_at="2026-08-29T00:00:00+00:00",
        body_preview="123456",
        raw_message=b"Subject: Code 123456\r\n\r\n123456",
    )


class MailServiceTests(unittest.TestCase):
    def test_fetch_serializes_records_and_invokes_progress_callback(self) -> None:
        account = make_account("user@example.com")
        seen = []

        def fake_fetch(received, **_kwargs):
            self.assertEqual(received.email, account.email)
            return [make_record(received.email)]

        result = MailService(fetch_function=fake_fetch).fetch(
            {
                "account_text": "user@example.com----password----client-id----refresh-token",
                "limit": 1,
            },
            ServiceConfig(),
            on_result=seen.append,
        )

        self.assertEqual(result["accounts"], 1)
        self.assertEqual(result["fetched"], 1)
        self.assertEqual(result["messages"][0]["account_email"], account.email)
        self.assertEqual(result["messages"][0]["verification"]["code"], "123456")
        self.assertEqual(result["messages"][0]["verification"]["confidence"], "high")
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0].is_success)

    def test_selected_account_is_filtered_before_fetch(self) -> None:
        calls: list[str] = []

        def fake_fetch(account, **_kwargs):
            calls.append(account.email)
            return []

        payload = {
            "account_text": "\n".join(
                [
                    "first@example.com----p----c----r",
                    "second@example.com----p----c----r",
                ]
            ),
            "account": "second@example.com",
            "mock": False,
        }
        result = MailService(fetch_function=fake_fetch).fetch(payload, ServiceConfig())

        self.assertEqual(calls, ["second@example.com"])
        self.assertEqual(result["accounts"], 1)

    def test_otp_overrides_only_its_special_defaults(self) -> None:
        seen: dict[str, object] = {}

        def fake_fetch(_account, **kwargs):
            seen.update(kwargs)
            return []

        MailService(fetch_function=fake_fetch).otp(
            {"account_text": "user@example.com----p----c----r"},
            ServiceConfig(default_imap_timeout=6, default_token_timeout=7),
        )

        self.assertFalse(seen["filter_recipient"])
        self.assertEqual(seen["limit"], WEB_DEFAULT_OTP_LIMIT)

    def test_otp_returns_server_verification_fields(self) -> None:
        result = MailService(
            fetch_function=lambda account, **kwargs: [make_record(account.email)]
        ).otp(
            {"account_text": "user@example.com----p----c----r"},
            ServiceConfig(),
        )

        message = result["messages"][0]
        self.assertEqual(
            set(message),
            {
                "subject", "body_preview", "sent_at", "code", "source",
                "confidence", "provider", "provider_label",
            },
        )
        self.assertEqual(message["subject"], "Code 123456")
        self.assertEqual(message["body_preview"], "123456")
        self.assertEqual(message["sent_at"], "2026-08-29T00:00:00+00:00")
        self.assertEqual(message["code"], "123456")
        self.assertEqual(message["source"], "关键词附近")
        self.assertEqual(message["confidence"], "high")
        self.assertEqual(message["provider"], "generic")
        self.assertEqual(message["provider_label"], "通用")

    def test_web_input_has_a_bounded_account_count(self) -> None:
        account_text = "\n".join(
            f"user-{index}@example.com----p----c----r"
            for index in range(3)
        )

        with self.assertRaisesRegex(ValueError, "account count"):
            MailService().prepare_fetch(
                {"account_text": account_text, "mock": True},
                ServiceConfig(max_account_count=2),
            )

    def test_prepare_fetch_uses_web_defaults_and_maps_options(self) -> None:
        prepared = MailService().prepare_fetch(
            {
                "account_text": "user@example.com----p----c----r",
                "mailbox": "Archive",
                "limit": 5,
                "imap_port": 1993,
                "filter_recipient": False,
                "max_workers": 3,
            },
            ServiceConfig(),
        )

        self.assertEqual(prepared.options.mailbox, "Archive")
        self.assertEqual(prepared.options.limit, 5)
        self.assertEqual(prepared.options.port, 993)
        self.assertEqual(prepared.options.imap_timeout, 8)
        self.assertEqual(prepared.options.token_timeout, 8)
        self.assertEqual(prepared.options.max_bytes, 16 * 1024)
        self.assertFalse(prepared.options.filter_recipient)
        self.assertEqual(prepared.max_workers, 3)

    def test_prepare_fetch_rejects_invalid_scalar_types_and_ranges(self) -> None:
        account_text = "user@example.com----p----c----r"
        cases = (
            ({"limit": "1"}, "limit"),
            ({"limit": 101}, "limit"),
            ({"filter_recipient": None}, "filter_recipient"),
            ({"max_workers": 17}, "max_workers"),
        )

        for fields, expected_error in cases:
            with self.subTest(fields=fields), self.assertRaisesRegex(
                ValueError,
                expected_error,
            ):
                MailService().prepare_fetch(
                    {"account_text": account_text, **fields},
                    ServiceConfig(),
                )

    def test_strict_payload_helpers_reject_bool_as_int_and_null_as_bool(self) -> None:
        with self.assertRaisesRegex(ValueError, "limit"):
            payload_int({"limit": True}, "limit", 20)
        with self.assertRaisesRegex(ValueError, "mock"):
            payload_bool({"mock": None}, "mock", False)

    def test_missing_selected_account_is_explicit(self) -> None:
        with self.assertRaisesRegex(AccountNotFoundError, "account not found"):
            MailService().prepare_fetch(
                {
                    "account_text": "user@example.com----p----c----r",
                    "account": "missing@example.com",
                },
                ServiceConfig(),
            )

    def test_fetch_failure_keeps_stage_and_partial_diagnostics(self) -> None:
        class AuthError(RuntimeError):
            stage = "auth"

        def fake_fetch(_account, **kwargs):
            diagnostics = kwargs["diagnostics"]
            diagnostics.timings["oauth_ms"] = 12
            raise AuthError("authenticate with XOAUTH2 failed: NO")

        result = MailService(fetch_function=fake_fetch).fetch(
            {"account_text": "user@example.com----p----c----r"},
            ServiceConfig(),
        )

        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["rows"][0]["stage"], "auth")
        self.assertEqual(result["rows"][0]["timings"]["oauth_ms"], 12)

    def test_web_payload_cannot_override_network_settings(self) -> None:
        seen: dict[str, object] = {}

        def fake_fetch(_account, **kwargs):
            seen.update(kwargs)
            return []

        MailService(fetch_function=fake_fetch).fetch(
            {
                "account_text": "user@example.com----p----c----r",
                "imap_host": "attacker",
                "imap_port": 1,
                "imap_timeout": 1,
                "token_endpoint": "https://attacker",
                "token_timeout": 1,
                "scope": "attacker",
            },
            ServiceConfig(default_imap_timeout=6, default_token_timeout=7),
        )

        self.assertEqual(seen["host"], "outlook.office365.com")
        self.assertEqual(seen["port"], 993)
        self.assertEqual(seen["imap_timeout"], 6)
        self.assertEqual(seen["token_timeout"], 7)
        self.assertEqual(seen["token_endpoint"], TOKEN_ENDPOINT)
        self.assertEqual(seen["scope"], DEFAULT_SCOPE)


if __name__ == "__main__":
    unittest.main()
