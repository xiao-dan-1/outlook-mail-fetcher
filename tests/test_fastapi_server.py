from __future__ import annotations

import asyncio
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from mail_receiver.fastapi_server import (
    FRONTEND_DIST_DIR,
    RequestSizeLimitMiddleware,
    ServerSettings,
    app,
    is_allowed_origin,
)
from mail_receiver.message_parsing import EmailRecord


ROOT = Path(__file__).resolve().parents[1]


def account_line(email: str) -> str:
    return f"{email}----password----client-id----refresh-token"


def sample_record(account_email: str = "a@example.com") -> EmailRecord:
    return EmailRecord(
        account_email=account_email,
        mailbox="INBOX",
        uid="42",
        uidvalidity="7",
        message_id="<42@example.com>",
        subject="Verification code",
        sender="sender@example.com",
        recipients=account_email,
        sent_at="2026-08-01T00:00:00+00:00",
        body_preview="Your code is 123456",
        raw_message=b"Subject: Verification code\r\n\r\nYour code is 123456",
    )


class FastApiServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self) -> None:
        self.client.close()

    def test_invalid_account_text_returns_json_400(self) -> None:
        response = self.client.post("/api/accounts", json={"account_text": "bad"})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.headers["content-type"], "application/json")
        self.assertIn("line 1", response.json()["error"])

    def test_account_response_contains_no_credentials(self) -> None:
        response = self.client.post(
            "/api/accounts", json={"account_text": account_line("user@example.com")}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()["accounts"][0]), {"line", "email"})

    def test_non_object_and_invalid_json_payloads_return_json_400(self) -> None:
        responses = (
            self.client.post(
                "/api/accounts",
                content=b"{",
                headers={"Content-Type": "application/json"},
            ),
            self.client.post("/api/accounts", json=[]),
        )

        for response in responses:
            with self.subTest(body=response.text):
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "invalid_request")

    def test_web_request_fields_are_typed_and_unknown_fields_rejected(self) -> None:
        response = self.client.post(
            "/api/fetch",
            json={
                "account_text": account_line("user@example.com"),
                "unexpected": True,
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "invalid_request")

    def test_mock_fetch_uses_the_shared_service_contract(self) -> None:
        response = self.client.post(
            "/api/fetch",
            json={"account_text": account_line("user@outlook.com"), "mock": True, "limit": 1},
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["accounts"], 1)
        self.assertEqual(data["fetched"], 1)
        self.assertEqual(data["messages"][0]["account_email"], "user@outlook.com")
        verification = data["messages"][0]["verification"]
        self.assertEqual(
            set(verification),
            {"code", "source", "confidence", "provider", "provider_label"},
        )
        self.assertIsNone(verification["provider"])
        self.assertIsNone(verification["provider_label"])

    def test_missing_account_is_a_not_found_error(self) -> None:
        response = self.client.post(
            "/api/fetch",
            json={
                "account_text": account_line("user@example.com"),
                "account": "missing@example.com",
                "mock": True,
            },
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "account_not_found")

    def test_otp_response_is_small_and_compatible(self) -> None:
        with patch(
            "mail_receiver.fastapi_server.mock_messages",
            return_value=[sample_record("user@outlook.com")],
        ):
            response = self.client.post(
                "/api/otp",
                json={
                    "account_text": account_line("user@outlook.com"),
                    "mock": True,
                    "limit": 1,
                },
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(set(data), {"rows", "messages"})
        self.assertEqual(
            set(data["messages"][0]),
            {
                "subject", "body_preview", "sent_at", "code", "source",
                "confidence", "provider", "provider_label",
            },
        )
        self.assertEqual(data["messages"][0]["code"], "123456")
        self.assertEqual(data["messages"][0]["source"], "关键词附近")
        self.assertEqual(data["messages"][0]["confidence"], "high")
        self.assertEqual(data["messages"][0]["provider"], "generic")
        self.assertEqual(data["messages"][0]["provider_label"], "通用")

    @unittest.skipUnless(FRONTEND_DIST_DIR.is_dir(), "run npm run build first")
    def test_root_serves_a_built_frontend_and_its_main_asset(self) -> None:
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        match = re.search(r'src="(/assets/[^\"]+\.js)"', response.text)
        self.assertIsNotNone(match)
        self.assertEqual(self.client.get(match.group(1)).status_code, 200)

    def test_websocket_returns_serialized_messages_and_correct_counts(self) -> None:
        accounts = "\n".join(
            [account_line("a@example.com"), account_line("b@example.com")]
        )

        def fake_fetch(account, **_kwargs):
            if account.email == "b@example.com":
                raise RuntimeError("imap failed")
            return [sample_record(account.email)]

        with patch("mail_receiver.fastapi_server.fetch_messages", side_effect=fake_fetch):
            with self.client.websocket_connect("/ws/fetch") as websocket:
                websocket.send_json({"account_text": accounts, "limit": 1})
                events = []
                while True:
                    event = websocket.receive_json()
                    events.append(event)
                    if event["status"] == "completed":
                        break

        self.assertEqual(events[0]["status"], "started")
        progress = [event for event in events if event["status"] == "progress"]
        failures = [event for event in events if event["status"] == "account_failed"]
        self.assertEqual(len(progress), 1)
        self.assertEqual(len(failures), 1)
        self.assertEqual(progress[0]["fetched"], 1)
        self.assertIsInstance(progress[0]["messages"], list)
        self.assertEqual(progress[0]["messages"][0]["uid"], "42")
        self.assertEqual(progress[0]["messages"][0]["verification"]["code"], "123456")
        self.assertEqual(events[-1]["completed"], 2)
        self.assertEqual(events[-1]["failed"], 1)

    def test_websocket_validation_errors_use_one_error_field(self) -> None:
        with self.client.websocket_connect("/ws/fetch") as websocket:
            websocket.send_json({})
            event = websocket.receive_json()

        self.assertEqual(event["status"], "error")
        self.assertEqual(event["error"], "account_text is required")
        self.assertNotIn("message", event)

    def test_websocket_requires_an_object_payload(self) -> None:
        with self.client.websocket_connect("/ws/fetch") as websocket:
            websocket.send_json([])
            event = websocket.receive_json()

        self.assertEqual(event["status"], "error")
        self.assertEqual(event["error"], "request payload must be an object")

    def test_oversized_http_payload_is_rejected_before_parsing(self) -> None:
        response = self.client.post(
            "/api/accounts",
            content=b"{" + b"x" * (1024 * 1024) + b"}",
            headers={"Content-Type": "application/json"},
        )

        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json()["code"], "request_too_large")

    def test_chunked_oversized_payload_cannot_bypass_the_limit(self) -> None:
        received = []
        sent = []

        async def fake_app(scope, receive, send):
            while True:
                message = await receive()
                received.append(message)
                if not message.get("more_body"):
                    return

        messages = iter(
            [
                {
                    "type": "http.request",
                    "body": b'{"account_text":"',
                    "more_body": True,
                },
                {
                    "type": "http.request",
                    "body": b"x" * (1024 * 1024),
                    "more_body": True,
                },
            ]
        )

        async def receive():
            return next(messages)

        async def send(message):
            sent.append(message)

        asyncio.run(
            RequestSizeLimitMiddleware(fake_app)(
                {
                    "type": "http",
                    "path": "/api/accounts",
                    "method": "POST",
                    "headers": [],
                },
                receive,
                send,
            )
        )

        self.assertEqual(sent[0]["status"], 413)
        self.assertIn(b"request_too_large", sent[1]["body"])
        self.assertEqual(len(received), 1)

    def test_module_import_does_not_depend_on_current_working_directory(self) -> None:
        environment = os.environ.copy()
        environment["PYTHONPATH"] = str(ROOT)
        result = subprocess.run(
            [sys.executable, "-c", "import mail_receiver.fastapi_server"],
            cwd=Path(tempfile.gettempdir()),
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_websocket_origin_policy(self) -> None:
        self.assertTrue(is_allowed_origin(None, "testserver"))
        self.assertTrue(is_allowed_origin("http://testserver", "testserver", scheme="ws"))
        self.assertTrue(is_allowed_origin("https://ui.example", "other", ("https://ui.example",)))
        self.assertFalse(is_allowed_origin("https://evil.example", "testserver", scheme="ws"))
        self.assertFalse(is_allowed_origin("http://[", "testserver", scheme="ws"))

    def test_websocket_rejects_evil_origin_before_accept(self) -> None:
        with self.assertRaises(WebSocketDisconnect) as context:
            with self.client.websocket_connect(
                "/ws/fetch", headers={"origin": "https://evil.example"}
            ):
                pass
        self.assertEqual(context.exception.code, 1008)

    def test_websocket_invalid_dto_is_generic(self) -> None:
        with self.client.websocket_connect("/ws/fetch") as websocket:
            websocket.send_json({"account_text": account_line("u@example.com"), "limit": "1"})
            event = websocket.receive_json()
        self.assertEqual(event, {"type": "progress", "status": "error", "error": "invalid request payload"})

    def test_request_model_defaults_match_api_contract(self) -> None:
        schemas = self.client.get("/openapi.json").json()["components"]["schemas"]
        fetch = schemas["FetchRequest"]["properties"]
        otp = schemas["OtpRequest"]["properties"]
        self.assertEqual(fetch["limit"]["default"], 20)
        self.assertEqual(fetch["filter_recipient"]["default"], True)
        self.assertIsNone(fetch["max_workers"].get("default"))
        self.assertEqual(otp["limit"]["default"], 50)
        self.assertEqual(otp["filter_recipient"]["default"], False)


if __name__ == "__main__":
    unittest.main()
