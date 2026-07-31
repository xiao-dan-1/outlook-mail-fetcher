from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from mail_receiver.fastapi_server import app
from mail_receiver.message_parsing import EmailRecord


ROOT = Path(__file__).resolve().parents[1]


def sample_account_line(email: str) -> str:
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

    def test_invalid_account_text_returns_json_400(self) -> None:
        response = self.client.post("/api/accounts", json={"account_text": "bad"})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.headers["content-type"], "application/json")
        self.assertIn("line 1", response.json()["error"])

    def test_vite_assets_are_served_from_root(self) -> None:
        root_response = self.client.get("/")

        self.assertEqual(root_response.status_code, 200)
        asset_match = re.search(r'src="(/[^"]*assets/[^"]+\.js)"', root_response.text)
        self.assertIsNotNone(asset_match)
        self.assertEqual(self.client.get(asset_match.group(1)).status_code, 200)

    def test_pwa_manifest_references_served_files(self) -> None:
        manifest_response = self.client.get("/manifest.webmanifest")

        self.assertEqual(manifest_response.status_code, 200)
        self.assertEqual(self.client.get("/registerSW.js").status_code, 200)
        manifest = manifest_response.json()
        self.assertEqual(manifest["lang"], "zh-CN")
        for icon in manifest["icons"]:
            with self.subTest(icon=icon["src"]):
                self.assertEqual(self.client.get(icon["src"]).status_code, 200)

    def test_module_import_does_not_depend_on_current_working_directory(self) -> None:
        environment = os.environ.copy()
        environment["PYTHONPATH"] = str(ROOT)

        result = subprocess.run(
            [sys.executable, "-c", "import mail_receiver.fastapi_server"],
            cwd=Path(os.environ.get("TEMP", ROOT)),
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_websocket_validation_error_uses_error_field(self) -> None:
        with self.client.websocket_connect("/ws/fetch") as websocket:
            websocket.send_json({})
            event = websocket.receive_json()

        self.assertEqual(event["status"], "error")
        self.assertEqual(event["error"], "account_text is required")
        self.assertNotIn("message", event)

    def test_websocket_selected_account_sends_serialized_messages(self) -> None:
        account_text = "\n".join(
            [sample_account_line("a@example.com"), sample_account_line("b@example.com")]
        )

        with patch(
            "mail_receiver.fastapi_server.OutlookAccountMailFetcher.fetch",
            return_value=[sample_record()],
        ) as fetch:
            with self.client.websocket_connect("/ws/fetch") as websocket:
                websocket.send_json(
                    {
                        "account_text": account_text,
                        "account": "a@example.com",
                        "limit": 1,
                    }
                )
                started = websocket.receive_json()
                progress = websocket.receive_json()
                completed = websocket.receive_json()

        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(started["total"], 1)
        self.assertEqual(progress["status"], "progress")
        self.assertEqual(progress["fetched"], 1)
        self.assertIsInstance(progress["messages"], list)
        self.assertEqual(progress["messages"][0]["account_email"], "a@example.com")
        self.assertEqual(progress["messages"][0]["uid"], "42")
        self.assertEqual(completed["completed"], 1)


if __name__ == "__main__":
    unittest.main()
