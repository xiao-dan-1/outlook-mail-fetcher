import base64
from pathlib import Path
from contextlib import redirect_stdout
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import io
import json
import socket
import threading
import time
from tempfile import TemporaryDirectory
import unittest

from unittest.mock import patch

from mail_receiver import web
from mail_receiver.accounts import Account
from mail_receiver.application import AccountCheckOptions
from mail_receiver.imap_client import AccountCheckResult, EmailRecord
from mail_receiver.web import (
    WebConfig,
    build_parser,
    check_accounts_data,
    create_handler,
    fetch_data,
    inspect_accounts_data,
    inspect_input_accounts_data,
)


class WebServiceTests(unittest.TestCase):
    def test_mailto_alias_is_normalized_and_preserved_as_mock_identity(self) -> None:
        target = "PleasantPackey4209+b@outlook.com"
        account_text = (
            f"mailto:{target}----secret----client----refresh-token"
        )

        parsed = inspect_input_accounts_data(
            {"account_text": account_text},
            WebConfig(),
        )
        fetched = fetch_data(
            {
                "account_text": account_text,
                "account": f"mailto:{target}",
                "limit": 1,
                "mock": True,
            },
            WebConfig(),
        )

        self.assertEqual(parsed["accounts"][0]["email"], target)
        self.assertEqual(fetched["rows"][0]["email"], target)
        self.assertEqual(fetched["messages"][0]["account_email"], target)
        self.assertEqual(fetched["messages"][0]["recipients"], target)

    def test_log_message_escapes_address_and_formatted_request_before_logging(self) -> None:
        handler_type = create_handler(WebConfig())
        handler = object.__new__(handler_type)

        with patch.object(
            handler_type,
            "address_string",
            return_value="client\r\nFORGED\x1b\x00\u2028",
        ), patch("mail_receiver.web.LOGGER.info") as info:
            handler.log_message("request %s", "path\r\nINJECT\x1b[31m\x00\u2029")

        info.assert_called_once_with(
            "%s - %s",
            "client\\r\\nFORGED\\x1b\\x00\\u2028",
            "request path\\r\\nINJECT\\x1b[31m\\x00\\u2029",
        )
        for argument in info.call_args.args[1:]:
            self.assertNotIn("\r", argument)
            self.assertNotIn("\n", argument)
            self.assertNotIn("\x1b", argument)
            self.assertNotIn("\x00", argument)
            self.assertNotIn("\u2028", argument)
            self.assertNotIn("\u2029", argument)

    def request_json(
        self,
        method: str,
        path: str,
        *,
        body: bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> tuple[int, str | None, dict]:
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(WebConfig()))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        conn = HTTPConnection("127.0.0.1", server.server_address[1], timeout=2)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            response_body = json.loads(response.read().decode("utf-8"))
            return response.status, response.getheader("Content-Type"), response_body
        finally:
            conn.close()
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def assert_json_error(self, response: tuple[int, str | None, dict], status: int) -> None:
        response_status, content_type, body = response
        self.assertEqual(response_status, status)
        self.assertEqual(content_type, "application/json; charset=utf-8")
        self.assertIsInstance(body["error"], str)

    def request_raw_json(
        self,
        request: bytes,
        *,
        max_body_bytes: int = 1024 * 1024,
        read_timeout: float = 0.1,
        shutdown_write: bool = False,
        client_timeout: float = 1.0,
        expect_eof: bool = False,
        delayed_chunks: tuple[bytes, ...] = (),
        chunk_delay: float = 0.0,
    ) -> tuple[int, str | None, dict]:
        handler = create_handler(WebConfig())
        handler.max_json_body_bytes = max_body_bytes
        handler.request_read_timeout = read_timeout
        handler.protocol_version = "HTTP/1.1"
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        sock = socket.create_connection(server.server_address, timeout=client_timeout)
        sock.settimeout(client_timeout)
        sender_thread: threading.Thread | None = None
        try:
            sock.sendall(request)
            if delayed_chunks:
                def send_delayed_chunks() -> None:
                    for chunk in delayed_chunks:
                        time.sleep(chunk_delay)
                        try:
                            sock.sendall(chunk)
                        except OSError:
                            break

                sender_thread = threading.Thread(target=send_delayed_chunks, daemon=True)
                sender_thread.start()
            if shutdown_write:
                sock.shutdown(socket.SHUT_WR)
            chunks: list[bytes] = []
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
                response_bytes = b"".join(chunks)
                if b"\r\n\r\n" not in response_bytes:
                    continue
                header_bytes, body = response_bytes.split(b"\r\n\r\n", 1)
                content_length = 0
                for line in header_bytes.split(b"\r\n")[1:]:
                    if line.lower().startswith(b"content-length:"):
                        content_length = int(line.split(b":", 1)[1].strip())
                        break
                if len(body) >= content_length and not expect_eof:
                    break
        finally:
            sock.close()
            if sender_thread is not None:
                sender_thread.join(timeout=1)
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        response_bytes = b"".join(chunks)
        self.assertIn(b"\r\n\r\n", response_bytes)
        header_bytes, body = response_bytes.split(b"\r\n\r\n", 1)
        status = int(header_bytes.split(b"\r\n", 1)[0].split()[1])
        content_type = None
        for line in header_bytes.split(b"\r\n")[1:]:
            if line.lower().startswith(b"content-type:"):
                content_type = line.split(b":", 1)[1].strip().decode("ascii")
                break
        return status, content_type, json.loads(body.decode("utf-8"))

    def test_post_invalid_json_returns_json_bad_request(self) -> None:
        response = self.request_json(
            "POST",
            "/api/accounts",
            body=b'{"account_text":',
            headers={"Content-Type": "application/json"},
        )

        self.assert_json_error(response, 400)

    def test_post_invalid_utf8_returns_json_bad_request(self) -> None:
        response = self.request_json("POST", "/api/accounts", body=b"\xff")

        self.assert_json_error(response, 400)

    def test_post_invalid_content_length_returns_json_bad_request(self) -> None:
        for content_length in ("not-a-number", "-1", "+2"):
            with self.subTest(content_length=content_length):
                response = self.request_json(
                    "POST",
                    "/api/accounts",
                    body=b"{}",
                    headers={"Content-Length": content_length},
                )

                self.assert_json_error(response, 400)
                self.assertIn("Content-Length", response[2]["error"])

    def test_post_requires_top_level_json_object(self) -> None:
        for body in (b"[]", b"null", b'"text"', b"42"):
            with self.subTest(body=body):
                response = self.request_json("POST", "/api/accounts", body=body)

                self.assert_json_error(response, 400)
                self.assertIn("object", response[2]["error"])

    def test_post_rejects_non_finite_json_constants(self) -> None:
        account_text = "user@outlook.com----secret----client----refresh-token"
        for constant in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(constant=constant):
                body = json.dumps({"account_text": account_text})[:-1] + f', "value": {constant}}}'
                response = self.request_json("POST", "/api/accounts", body=body.encode("utf-8"))

                self.assert_json_error(response, 400)
                self.assertIn(constant, response[2]["error"])

    def test_fetch_rejects_non_integer_limit_over_http(self) -> None:
        account_text = "user@outlook.com----secret----client----refresh-token"
        for limit in (1.9, True, "8"):
            with self.subTest(limit=limit):
                response = self.request_json(
                    "POST",
                    "/api/fetch",
                    body=json.dumps(
                        {"account_text": account_text, "mock": True, "limit": limit}
                    ).encode("utf-8"),
                )

                self.assert_json_error(response, 400)
                self.assertIn("limit", response[2]["error"])

    def test_check_rejects_non_integer_imap_port_over_http(self) -> None:
        response = self.request_json(
            "POST",
            "/api/check",
            body=json.dumps(
                {
                    "account_text": "user@outlook.com----secret----client----refresh-token",
                    "imap_port": "abc",
                }
            ).encode("utf-8"),
        )

        self.assert_json_error(response, 400)
        self.assertIn("imap_port", response[2]["error"])

    def test_fetch_rejects_string_boolean_fields_over_http(self) -> None:
        account_text = "user@outlook.com----secret----client----refresh-token"
        for name in ("mock", "include_raw", "stop_on_error", "filter_recipient"):
            with self.subTest(name=name):
                response = self.request_json(
                    "POST",
                    "/api/fetch",
                    body=json.dumps(
                        {"account_text": account_text, "mock": True, name: "false"}
                    ).encode("utf-8"),
                )

                self.assert_json_error(response, 400)
                self.assertIn(name, response[2]["error"])

    def test_fetch_rejects_null_recipient_filter_over_http(self) -> None:
        response = self.request_json(
            "POST",
            "/api/fetch",
            body=json.dumps(
                {
                    "account_text": "user@outlook.com----secret----client----refresh-token",
                    "mock": True,
                    "filter_recipient": None,
                }
            ).encode("utf-8"),
        )

        self.assert_json_error(response, 400)
        self.assertIn("filter_recipient", response[2]["error"])

    def test_payload_int_rejects_non_finite_floats_with_field_name(self) -> None:
        for value in (float("inf"), float("-inf"), float("nan")):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "imap_timeout"):
                    web.payload_int({"imap_timeout": value}, "imap_timeout", 8)

    def test_payload_int_accepts_only_int_values(self) -> None:
        self.assertEqual(web.payload_int({}, "limit", 20), 20)
        self.assertEqual(web.payload_int({"limit": None}, "limit", 20), 20)
        self.assertEqual(web.payload_int({"limit": ""}, "limit", 20), 20)
        self.assertEqual(web.payload_int({"limit": 8}, "limit", 20), 8)
        for value in (True, False, 1.9, "8", "abc"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "limit"):
                    web.payload_int({"limit": value}, "limit", 20)

    def test_payload_bool_accepts_only_boolean_values(self) -> None:
        self.assertFalse(web.payload_bool({}, "mock", False))
        self.assertFalse(web.payload_bool({"mock": False}, "mock", True))
        self.assertTrue(web.payload_bool({"mock": True}, "mock", False))
        for value in (None, "false", "true", 0, 1, ""):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "mock"):
                    web.payload_bool({"mock": value}, "mock", False)

    def test_unknown_post_route_returns_json_not_found_without_reading_body(self) -> None:
        response = self.request_json(
            "POST",
            "/api/unknown",
            headers={"Content-Length": "not-a-number"},
        )

        self.assert_json_error(response, 404)

    def test_selected_account_missing_returns_json_not_found(self) -> None:
        account_text = "user@outlook.com----secret----client----refresh-token"
        for path, extra_payload in (
            ("/api/check", {}),
            ("/api/fetch", {"mock": True}),
        ):
            with self.subTest(path=path):
                response = self.request_json(
                    "POST",
                    path,
                    body=json.dumps(
                        {
                            "account_text": account_text,
                            "account": "missing@outlook.com",
                            **extra_payload,
                        }
                    ).encode("utf-8"),
                )

                self.assert_json_error(response, 404)
                self.assertIn("account not found", response[2]["error"])

    def test_missing_account_file_returns_json_not_found(self) -> None:
        with TemporaryDirectory() as directory:
            missing_file = Path(directory) / "missing.txt"
            encoded_file = str(missing_file).replace("\\", "/")
            requests = (
                ("GET", f"/api/accounts?account_file={encoded_file}", b""),
                (
                    "POST",
                    "/api/accounts",
                    json.dumps({"account_file": str(missing_file)}).encode("utf-8"),
                ),
                (
                    "POST",
                    "/api/check",
                    json.dumps({"account_file": str(missing_file)}).encode("utf-8"),
                ),
                (
                    "POST",
                    "/api/fetch",
                    json.dumps({"account_file": str(missing_file), "mock": True}).encode(
                        "utf-8"
                    ),
                ),
            )

            for method, path, body in requests:
                with self.subTest(method=method, path=path):
                    response = self.request_json(method, path, body=body)

                    self.assert_json_error(response, 404)
                    self.assertIn("missing.txt", response[2]["error"])

    def test_unexpected_callback_key_error_is_logged_and_returns_json_500(self) -> None:
        with self.assertLogs("mail_receiver.web", level="ERROR") as logs, patch(
            "mail_receiver.web.inspect_input_accounts_data",
            side_effect=KeyError("unexpected-key"),
        ):
            response = self.request_json("POST", "/api/accounts", body=b"{}")

        self.assert_json_error(response, 500)
        self.assertIn("unexpected-key", response[2]["error"])
        self.assertTrue(any("request failed" in entry for entry in logs.output))

    def test_unexpected_callback_log_escapes_full_traceback_without_changing_response(self) -> None:
        failure = "unexpected\r\nFORGED\x1b[31m\x00\u2028failure"

        with patch(
            "mail_receiver.web.inspect_input_accounts_data",
            side_effect=RuntimeError(failure),
        ), patch("mail_receiver.web.LOGGER.error") as error, patch(
            "mail_receiver.web.LOGGER.exception"
        ) as legacy_exception:
            response = self.request_json("POST", "/api/accounts", body=b"{}")

        legacy_exception.assert_not_called()
        error.assert_called_once()
        self.assertEqual(error.call_args.args[0], "request failed: %s")
        safe_traceback = error.call_args.args[1]
        self.assertIn("Traceback (most recent call last):\\n", safe_traceback)
        self.assertIn("web.py", safe_traceback)
        self.assertIn("RuntimeError", safe_traceback)
        self.assertIn(
            "unexpected\\r\\nFORGED\\x1b[31m\\x00\\u2028failure",
            safe_traceback,
        )
        for character in ("\r", "\n", "\x1b", "\x00", "\u2028"):
            self.assertNotIn(character, safe_traceback)
        self.assertEqual(response[2]["error"], failure)

    def test_post_empty_body_remains_an_empty_object(self) -> None:
        response = self.request_json("POST", "/api/accounts")

        self.assert_json_error(response, 400)
        self.assertIn("请先", response[2]["error"])

    def test_post_rejects_oversized_body_before_reading_it(self) -> None:
        response = self.request_raw_json(
            b"POST /api/accounts HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Length: 1048577\r\n"
            b"\r\n",
            expect_eof=True,
        )

        self.assert_json_error(response, 413)

    def test_post_partial_body_times_out(self) -> None:
        response = self.request_raw_json(
            b"POST /api/accounts HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Length: 10\r\n"
            b"\r\n"
            b"{",
            read_timeout=0.05,
            expect_eof=True,
        )

        self.assert_json_error(response, 408)

    def test_post_body_timeout_is_a_total_deadline(self) -> None:
        response = self.request_raw_json(
            b"POST /api/accounts HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Length: 7\r\n"
            b"\r\n"
            b"{",
            read_timeout=0.1,
            expect_eof=True,
            delayed_chunks=(b'"', b"a", b'"', b":", b"1", b"}"),
            chunk_delay=0.06,
        )

        self.assert_json_error(response, 408)

    def test_post_short_body_returns_bad_request(self) -> None:
        response = self.request_raw_json(
            b"POST /api/accounts HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Length: 10\r\n"
            b"Connection: close\r\n\r\n"
            b"{}",
            shutdown_write=True,
        )

        self.assert_json_error(response, 400)
        self.assertIn("incomplete", response[2]["error"].lower())

    def test_post_accepts_body_at_configured_limit(self) -> None:
        body = b'{"padding":"' + (b"x" * 46) + b'"}'
        self.assertEqual(len(body), 60)
        response = self.request_raw_json(
            b"POST /api/accounts HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Length: 60\r\n"
            b"Connection: close\r\n\r\n"
            + body,
            max_body_bytes=60,
        )

        self.assert_json_error(response, 400)
        self.assertNotEqual(response[0], 413)

    def test_web_parser_does_not_default_to_order_account_file(self) -> None:
        args = build_parser().parse_args([])

        self.assertIsNone(args.account_file)

    def test_main_without_account_file_does_not_print_account_file(self) -> None:
        class FakeServer:
            def __init__(self, _address, _handler):
                self.closed = False

            def serve_forever(self):
                return None

            def server_close(self):
                self.closed = True

        output = io.StringIO()

        with patch("mail_receiver.web.ThreadingHTTPServer", FakeServer), redirect_stdout(output):
            result = web.main(["--host", "127.0.0.1", "--port", "8765"])

        self.assertEqual(result, 0)
        self.assertIn("Mail receiver debug UI: http://127.0.0.1:8765/", output.getvalue())
        self.assertNotIn("account_file=", output.getvalue())

    def test_main_prints_account_file_when_explicitly_configured(self) -> None:
        class FakeServer:
            def __init__(self, _address, _handler):
                self.closed = False

            def serve_forever(self):
                return None

            def server_close(self):
                self.closed = True

        output = io.StringIO()

        with patch("mail_receiver.web.ThreadingHTTPServer", FakeServer), redirect_stdout(output):
            result = web.main(
                [
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8765",
                    "--account-file",
                    "accounts.txt",
                ]
            )

        self.assertEqual(result, 0)
        self.assertIn("account_file=accounts.txt", output.getvalue())

    def test_input_accounts_requires_text_or_configured_file(self) -> None:
        with self.assertRaisesRegex(ValueError, "请先粘贴账号信息"):
            inspect_input_accounts_data({}, WebConfig(account_file=None))

    def test_config_endpoint_uses_json_null_when_account_file_is_not_configured(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(WebConfig()))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = HTTPConnection("127.0.0.1", server.server_address[1], timeout=2)
            conn.request("GET", "/api/config")
            response = conn.getresponse()
            data = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.assertEqual(response.status, 200)
        self.assertIsNone(data["account_file"])
        self.assertRegex(data["version"], r"^\d+\.\d+\.\d+$")

    def test_inspect_accounts_returns_masked_accounts(self) -> None:
        with TemporaryDirectory() as directory:
            account_file = Path(directory) / "accounts.txt"
            account_file.write_text(
                "user@outlook.com----secret----client----refresh-token\n",
                encoding="utf-8",
            )

            data = inspect_accounts_data(account_file)

            self.assertEqual(data["count"], 1)
            self.assertEqual(data["accounts"][0]["email"], "user@outlook.com")
            self.assertNotEqual(data["accounts"][0]["password"], "secret")
            self.assertNotEqual(data["accounts"][0]["refresh_token"], "refresh-token")

    def test_mock_fetch_returns_messages_without_local_store(self) -> None:
        with TemporaryDirectory() as directory:
            base = Path(directory)
            account_file = base / "accounts.txt"
            db_path = base / "mail.sqlite3"
            account_file.write_text(
                "user@outlook.com----secret----client----refresh-token\n",
                encoding="utf-8",
            )
            config = WebConfig(account_file=account_file)

            fetch_result = fetch_data({"mock": True, "limit": 2}, config)

            self.assertEqual(fetch_result["accounts"], 1)
            self.assertEqual(fetch_result["fetched"], 2)
            self.assertEqual(fetch_result["failed"], 0)
            self.assertEqual(len(fetch_result["messages"]), 2)
            self.assertTrue(fetch_result["messages"][0]["raw_message_complete"])
            self.assertNotIn("raw_message", fetch_result["messages"][0])
            self.assertNotIn("raw_message_base64", fetch_result["messages"][0])
            self.assertEqual(fetch_result["messages"][0]["uidvalidity"], "mock")
            self.assertFalse(db_path.exists())

    def test_mock_fetch_can_include_raw_message_when_requested(self) -> None:
        with TemporaryDirectory() as directory:
            account_file = Path(directory) / "accounts.txt"
            account_file.write_text(
                "user@outlook.com----secret----client----refresh-token\n",
                encoding="utf-8",
            )
            config = WebConfig(account_file=account_file)

            fetch_result = fetch_data({"mock": True, "limit": 1, "include_raw": True}, config)

            self.assertEqual(fetch_result["fetched"], 1)
            message = fetch_result["messages"][0]
            self.assertTrue(message["raw_message_complete"])
            self.assertIn("raw_message", message)
            self.assertIn("Subject: Welcome debug message 1", message["raw_message"])
            self.assertEqual(
                base64.b64decode(message["raw_message_base64"]),
                message["raw_message"].encode("utf-8"),
            )
            self.assertEqual(message["uidvalidity"], "mock")

    def test_fetch_include_raw_preserves_non_utf8_bytes_as_base64(self) -> None:
        raw_message = b"Subject: Raw\r\n\r\ncaf\xe9"
        record = EmailRecord(
            account_email="user@outlook.com",
            mailbox="INBOX",
            uid="123",
            uidvalidity="456",
            message_id="<raw@example.com>",
            subject="Raw",
            sender="sender@example.com",
            recipients="user@outlook.com",
            sent_at=None,
            body_preview="caf�",
            raw_message=raw_message,
            raw_message_complete=False,
        )

        with patch("mail_receiver.web.fetch_messages", return_value=[record]):
            fetch_result = fetch_data(
                {
                    "account_text": "user@outlook.com----secret----client----refresh-token",
                    "include_raw": True,
                },
                WebConfig(),
            )

        message = fetch_result["messages"][0]
        self.assertIn("caf�", message["raw_message"])
        self.assertEqual(base64.b64decode(message["raw_message_base64"]), raw_message)
        self.assertFalse(message["raw_message_complete"])

    def test_mock_fetch_preserves_zero_limit(self) -> None:
        with TemporaryDirectory() as directory:
            account_file = Path(directory) / "accounts.txt"
            account_file.write_text(
                "user@outlook.com----secret----client----refresh-token\n",
                encoding="utf-8",
            )
            config = WebConfig(account_file=account_file)

            fetch_result = fetch_data({"mock": True, "limit": 0}, config)

            self.assertEqual(fetch_result["fetched"], 0)
            self.assertEqual(fetch_result["failed"], 0)
            self.assertEqual(fetch_result["messages"], [])

    def test_inline_fetch_returns_json_null_account_file(self) -> None:
        result = fetch_data(
            {
                "account_text": "user@outlook.com----secret----client----refresh-token",
                "mock": True,
                "limit": 0,
            },
            WebConfig(),
        )

        self.assertIsNone(result["account_file"])

    def test_fetch_rejects_limit_outside_server_range_before_work(self) -> None:
        account_text = "user@outlook.com----secret----client----refresh-token"
        for limit in (-1, 101, 1_000_000_000):
            with self.subTest(limit=limit), patch(
                "mail_receiver.web.mock_messages"
            ) as mock_fetch, patch("mail_receiver.web.fetch_messages") as real_fetch:
                with self.assertRaisesRegex(ValueError, "limit"):
                    fetch_data(
                        {"account_text": account_text, "mock": True, "limit": limit},
                        WebConfig(),
                    )

                mock_fetch.assert_not_called()
                real_fetch.assert_not_called()

    def test_fetch_accepts_server_limit_boundary(self) -> None:
        account_text = "user@outlook.com----secret----client----refresh-token"
        with patch("mail_receiver.web.mock_messages", return_value=[]) as mock_fetch:
            result = fetch_data(
                {"account_text": account_text, "mock": True, "limit": 100},
                WebConfig(),
            )

        self.assertEqual(result["failed"], 0)
        self.assertEqual(mock_fetch.call_args.kwargs["limit"], 100)

    def test_http_fetch_rejects_limit_outside_server_range(self) -> None:
        account_text = "user@outlook.com----secret----client----refresh-token"
        for limit in (-1, 101, 1_000_000_000):
            with self.subTest(limit=limit), patch(
                "mail_receiver.web.mock_messages"
            ) as mock_fetch, patch("mail_receiver.web.fetch_messages") as real_fetch:
                response = self.request_json(
                    "POST",
                    "/api/fetch",
                    body=json.dumps(
                        {"account_text": account_text, "mock": True, "limit": limit}
                    ).encode("utf-8"),
                )

                self.assert_json_error(response, 400)
                self.assertIn("limit", response[2]["error"])
                mock_fetch.assert_not_called()
                real_fetch.assert_not_called()

    def test_mock_fetch_can_limit_to_selected_account(self) -> None:
        with TemporaryDirectory() as directory:
            account_file = Path(directory) / "accounts.txt"
            account_file.write_text(
                "\n".join(
                    [
                        "first@outlook.com----secret----client----refresh-token",
                        "second@outlook.com----secret----client----refresh-token",
                    ]
                ),
                encoding="utf-8",
            )
            config = WebConfig(account_file=account_file)

            fetch_result = fetch_data(
                {"mock": True, "limit": 1, "account": "second@outlook.com"},
                config,
            )

            self.assertEqual(fetch_result["accounts"], 1)
            self.assertEqual(fetch_result["fetched"], 1)
            self.assertEqual(fetch_result["messages"][0]["account_email"], "second@outlook.com")

    def test_input_accounts_are_supported(self) -> None:
        with TemporaryDirectory() as directory:
            config = WebConfig(
                account_file=Path(directory) / "missing.txt",
            )

            data = inspect_input_accounts_data(
                {
                    "account_text": "user@outlook.com----secret----client----refresh-token",
                },
                config,
            )

            self.assertEqual(data["count"], 1)
            self.assertEqual(data["accounts"][0]["email"], "user@outlook.com")

    def test_check_accounts_uses_imap_validation_without_saving(self) -> None:
        with TemporaryDirectory() as directory:
            config = WebConfig(
                account_file=Path(directory) / "missing.txt",
            )

            with patch(
                "mail_receiver.web.check_account",
                return_value=AccountCheckResult(
                    account_email="user@outlook.com",
                    mailbox="INBOX",
                    message_count=7,
                ),
            ):
                data = check_accounts_data(
                    {
                        "account_text": "user@outlook.com----secret----client----refresh-token",
                    },
                    config,
                )

            self.assertEqual(data["ok"], 1)
            self.assertEqual(data["failed"], 0)
            self.assertEqual(data["rows"][0]["message_count"], 7)

    def test_check_accounts_passes_imap_timeout_to_core_client(self) -> None:
        with TemporaryDirectory() as directory:
            config = WebConfig(account_file=Path(directory) / "missing.txt")
            seen_kwargs = {}

            def fake_check(_account, **kwargs):
                seen_kwargs.update(kwargs)
                return AccountCheckResult(
                    account_email="user@outlook.com",
                    mailbox="INBOX",
                    message_count=1,
                )

            with patch("mail_receiver.web.check_account", side_effect=fake_check):
                data = check_accounts_data(
                    {
                        "account_text": "user@outlook.com----secret----client----refresh-token",
                        "imap_timeout": 8,
                    },
                    config,
                )

            self.assertEqual(data["ok"], 1)
            self.assertEqual(seen_kwargs["imap_timeout"], 8)

    def test_check_accounts_uses_fast_web_timeouts_by_default(self) -> None:
        with TemporaryDirectory() as directory:
            config = WebConfig(account_file=Path(directory) / "missing.txt")
            seen_kwargs = {}

            def fake_check(_account, **kwargs):
                seen_kwargs.update(kwargs)
                return AccountCheckResult(
                    account_email="user@outlook.com",
                    mailbox="INBOX",
                    message_count=1,
                )

            with patch("mail_receiver.web.check_account", side_effect=fake_check):
                data = check_accounts_data(
                    {
                        "account_text": "user@outlook.com----secret----client----refresh-token",
                    },
                    config,
                )

            self.assertEqual(data["ok"], 1)
            self.assertEqual(seen_kwargs["imap_timeout"], 8)
            self.assertEqual(seen_kwargs["token_timeout"], 8)

    def test_check_accounts_stop_on_error_keeps_full_account_count_and_first_failure_row(self) -> None:
        calls: list[str] = []
        failure = "authenticate with XOAUTH2 failed: NO"

        def fake_check(account, **_kwargs):
            calls.append(account.email)
            if len(calls) > 1:
                self.fail("second account must not be checked after the first failure")
            raise RuntimeError(failure)

        with patch("mail_receiver.web.check_account", side_effect=fake_check):
            response = check_accounts_data(
                {
                    "account_text": (
                        "first@outlook.com----fake-pass-1----fake-client-1----fake-refresh-1\n"
                        "second@outlook.com----fake-pass-2----fake-client-2----fake-refresh-2"
                    ),
                    "stop_on_error": True,
                },
                WebConfig(),
            )

        self.assertEqual(calls, ["first@outlook.com"])
        self.assertEqual(response["accounts"], 2)
        self.assertEqual(response["ok"], 0)
        self.assertEqual(response["failed"], 1)
        self.assertEqual(
            response["rows"],
            [
                {
                    "email": "first@outlook.com",
                    "ok": False,
                    "stage": "auth",
                    "mailbox": "INBOX",
                    "message_count": None,
                    "error": failure,
                }
            ],
        )

    def test_outlook_mailbox_checker_maps_core_check_result(self) -> None:
        from mail_receiver.mail_fetching import OutlookAccountMailboxChecker

        account = Account(
            email="adapter@outlook.com",
            password="fake-password",
            client_id="fake-client",
            refresh_token="fake-refresh",
            source_line=4,
        )
        seen_kwargs = {}

        def fake_check(_account, **kwargs):
            seen_kwargs.update(kwargs)
            return AccountCheckResult(
                account_email=account.email,
                mailbox="Archive",
                message_count=12,
            )

        result = OutlookAccountMailboxChecker(fake_check).check(
            account,
            AccountCheckOptions(
                mailbox="Archive",
                host="imap.example.test",
                port=1993,
                imap_timeout=6,
                token_endpoint="https://example.test/token",
                scope="scope",
                token_timeout=7,
                debug=True,
            ),
        )

        self.assertEqual(result.mailbox, "Archive")
        self.assertEqual(result.message_count, 12)
        self.assertEqual(seen_kwargs["host"], "imap.example.test")
        self.assertEqual(seen_kwargs["imap_timeout"], 6)
        self.assertEqual(seen_kwargs["token_timeout"], 7)
        self.assertTrue(seen_kwargs["debug"])

    def test_fetch_passes_imap_timeout_to_core_client(self) -> None:
        with TemporaryDirectory() as directory:
            config = WebConfig(account_file=Path(directory) / "missing.txt")
            seen_kwargs = {}

            def fake_fetch(_account, **kwargs):
                seen_kwargs.update(kwargs)
                return []

            with patch("mail_receiver.web.fetch_messages", side_effect=fake_fetch):
                data = fetch_data(
                    {
                        "account_text": "user@outlook.com----secret----client----refresh-token",
                        "limit": 1,
                        "imap_timeout": 6,
                    },
                    config,
                )

            self.assertEqual(data["failed"], 0)
            self.assertEqual(seen_kwargs["imap_timeout"], 6)

    def test_fetch_passes_recipient_filter_to_core_client(self) -> None:
        account_text = "user@outlook.com----secret----client----refresh-token"

        for requested, expected in ((False, False), (None, True)):
            with self.subTest(filter_recipient=requested):
                seen_kwargs = {}

                def fake_fetch(_account, **kwargs):
                    seen_kwargs.update(kwargs)
                    return []

                payload = {
                    "account_text": account_text,
                    "limit": 1,
                }
                if requested is not None:
                    payload["filter_recipient"] = requested

                with patch("mail_receiver.web.fetch_messages", side_effect=fake_fetch):
                    data = fetch_data(payload, WebConfig())

                self.assertEqual(data["failed"], 0)
                self.assertIs(seen_kwargs["filter_recipient"], expected)

    def test_fetch_processes_multiple_accounts_concurrently(self) -> None:
        with TemporaryDirectory() as directory:
            config = WebConfig(account_file=Path(directory) / "missing.txt")
            barrier = threading.Barrier(2, timeout=2)
            worker_threads: set[int] = set()
            worker_lock = threading.Lock()

            def fake_fetch(_account, **_kwargs):
                with worker_lock:
                    worker_threads.add(threading.get_ident())
                barrier.wait()
                return []

            with patch("mail_receiver.web.fetch_messages", side_effect=fake_fetch):
                data = fetch_data(
                    {
                        "account_text": (
                            "first@outlook.com----secret----client----refresh-token\n"
                            "second@outlook.com----secret----client----refresh-token"
                        ),
                        "limit": 1,
                        "max_workers": 2,
                    },
                    config,
                )

            self.assertEqual(data["failed"], 0)
            self.assertEqual([row["email"] for row in data["rows"]], [
                "first@outlook.com",
                "second@outlook.com",
            ])
            self.assertEqual(len(worker_threads), 2)

    def test_fetch_rejects_worker_counts_outside_safe_range(self) -> None:
        config = WebConfig()
        account_text = "user@outlook.com----secret----client----refresh-token"

        for worker_count in (0, 17):
            with self.subTest(worker_count=worker_count), self.assertRaisesRegex(
                ValueError,
                "max_workers must be between 1 and 16",
            ):
                fetch_data(
                    {
                        "account_text": account_text,
                        "mock": True,
                        "max_workers": worker_count,
                    },
                    config,
                )

    def test_fetch_uses_fast_web_timeouts_by_default(self) -> None:
        with TemporaryDirectory() as directory:
            config = WebConfig(account_file=Path(directory) / "missing.txt")
            seen_kwargs = {}

            def fake_fetch(_account, **kwargs):
                seen_kwargs.update(kwargs)
                return []

            with patch("mail_receiver.web.fetch_messages", side_effect=fake_fetch):
                data = fetch_data(
                    {
                        "account_text": "user@outlook.com----secret----client----refresh-token",
                        "limit": 5,
                    },
                    config,
                )

            self.assertEqual(data["failed"], 0)
            self.assertEqual(seen_kwargs["imap_timeout"], 8)
            self.assertEqual(seen_kwargs["token_timeout"], 8)

    def test_fetch_failure_rows_classify_failure_stage(self) -> None:
        cases = {
            "token refresh network error: timed out": "oauth",
            "connect to outlook.office365.com:993 timed out": "connect",
            "authenticate with XOAUTH2 failed: NO": "auth",
            "select mailbox 'INBOX' timed out": "select",
            "failed to fetch messages 996:*: NO": "fetch",
        }
        for message, expected_stage in cases.items():
            with self.subTest(message=message), TemporaryDirectory() as directory:
                config = WebConfig(account_file=Path(directory) / "missing.txt")

                with patch("mail_receiver.web.fetch_messages", side_effect=RuntimeError(message)):
                    data = fetch_data(
                        {
                            "account_text": "user@outlook.com----secret----client----refresh-token",
                            "limit": 5,
                        },
                        config,
                    )

                self.assertEqual(data["failed"], 1)
                self.assertEqual(data["rows"][0]["stage"], expected_stage)

    def test_fetch_failure_log_escapes_account_and_error_without_changing_response(self) -> None:
        account_email = "user\x1b\x00@outlook.com"
        failure = "oauth\r\nFORGED\x1b[31m\x00\u2028failure"

        with patch(
            "mail_receiver.web.fetch_messages",
            side_effect=RuntimeError(failure),
        ), patch("mail_receiver.web.LOGGER.info") as info:
            data = fetch_data(
                {
                    "account_text": (
                        f"{account_email}----secret----client----refresh-token"
                    ),
                    "limit": 1,
                },
                WebConfig(),
            )

        info.assert_called_once_with(
            "fetch failed for %s: %s",
            "user\\x1b\\x00@outlook.com",
            "oauth\\r\\nFORGED\\x1b[31m\\x00\\u2028failure",
        )
        for argument in info.call_args.args[1:]:
            self.assertNotIn("\r", argument)
            self.assertNotIn("\n", argument)
            self.assertNotIn("\x1b", argument)
            self.assertNotIn("\x00", argument)
            self.assertNotIn("\u2028", argument)
        self.assertEqual(data["rows"][0]["email"], account_email)
        self.assertEqual(data["rows"][0]["error"], failure)

    def test_error_classification_prefers_specific_stage_over_connection_words(self) -> None:
        cases = {
            "authenticate with XOAUTH2 connection reset": "auth",
            "token refresh network error: connection refused": "oauth",
            "oauth endpoint connection reset": "oauth",
            "select mailbox connection reset": "select",
            "failed to fetch messages: connection reset": "fetch",
            "failed to search message UIDs: NO": "fetch",
            "search message UIDs failed: connection reset": "fetch",
            "search message UIDs timed out": "fetch",
            "fetch message UIDs 1,2 failed: connection reset": "fetch",
            "fetch message UIDs 1,2 timed out": "fetch",
            "connect to outlook.office365.com:993 failed": "connect",
            "message UIDs connection reset": "connect",
            "message UIDs were malformed": "unknown",
            "message UIDs timed out": "unknown",
        }

        for message, expected_stage in cases.items():
            with self.subTest(message=message):
                self.assertEqual(web.classify_error(message), expected_stage)

    def test_fetch_uses_partial_preview_fetch_by_default(self) -> None:
        with TemporaryDirectory() as directory:
            config = WebConfig(account_file=Path(directory) / "missing.txt")
            seen_kwargs = {}

            def fake_fetch(_account, **kwargs):
                seen_kwargs.update(kwargs)
                return []

            with patch("mail_receiver.web.fetch_messages", side_effect=fake_fetch):
                data = fetch_data(
                    {
                        "account_text": "user@outlook.com----secret----client----refresh-token",
                        "limit": 5,
                    },
                    config,
                )

            self.assertEqual(data["failed"], 0)
            self.assertEqual(seen_kwargs["limit"], 5)
            self.assertEqual(seen_kwargs["max_bytes"], 16384)

    def test_fetch_include_raw_uses_full_message_fetch(self) -> None:
        with TemporaryDirectory() as directory:
            config = WebConfig(account_file=Path(directory) / "missing.txt")
            seen_kwargs = {}

            def fake_fetch(_account, **kwargs):
                seen_kwargs.update(kwargs)
                return []

            with patch("mail_receiver.web.fetch_messages", side_effect=fake_fetch):
                data = fetch_data(
                    {
                        "account_text": "user@outlook.com----secret----client----refresh-token",
                        "limit": 5,
                        "include_raw": True,
                    },
                    config,
                )

            self.assertEqual(data["failed"], 0)
            self.assertEqual(seen_kwargs["limit"], 5)
            self.assertIsNone(seen_kwargs["max_bytes"])

    def test_fetch_rows_include_elapsed_milliseconds_per_account(self) -> None:
        with TemporaryDirectory() as directory:
            config = WebConfig(account_file=Path(directory) / "missing.txt")

            def fake_fetch(_account, **_kwargs):
                return []

            with patch("mail_receiver.web.fetch_messages", side_effect=fake_fetch):
                data = fetch_data(
                    {
                        "account_text": "user@outlook.com----secret----client----refresh-token",
                        "limit": 1,
                    },
                    config,
                )

            self.assertEqual(data["failed"], 0)
            self.assertIsInstance(data["rows"][0]["elapsed_ms"], int)
            self.assertGreaterEqual(data["rows"][0]["elapsed_ms"], 0)

    def test_fetch_rows_include_stage_timings_and_downloaded_bytes(self) -> None:
        with TemporaryDirectory() as directory:
            config = WebConfig(account_file=Path(directory) / "missing.txt")

            def fake_fetch(_account, **kwargs):
                diagnostics = kwargs["diagnostics"]
                diagnostics.timings.update(
                    {
                        "oauth_ms": 11,
                        "connect_ms": 22,
                        "auth_ms": 33,
                        "select_ms": 44,
                        "fetch_ms": 2500,
                        "parse_ms": 55,
                    }
                )
                diagnostics.raw_bytes = 1536
                diagnostics.message_count = 1
                return []

            with patch("mail_receiver.web.fetch_messages", side_effect=fake_fetch):
                data = fetch_data(
                    {
                        "account_text": "user@outlook.com----secret----client----refresh-token",
                        "limit": 1,
                    },
                    config,
                )

            row = data["rows"][0]
            self.assertEqual(data["failed"], 0)
            self.assertEqual(row["timings"]["fetch_ms"], 2500)
            self.assertEqual(row["raw_bytes"], 1536)
            self.assertEqual(row["downloaded_bytes"], 1536)
            self.assertEqual(row["message_count"], 1)

    def test_fetch_failure_rows_keep_partial_stage_diagnostics(self) -> None:
        with TemporaryDirectory() as directory:
            config = WebConfig(account_file=Path(directory) / "missing.txt")

            def fake_fetch(_account, **kwargs):
                diagnostics = kwargs["diagnostics"]
                diagnostics.timings["connect_ms"] = 8001
                raise RuntimeError("connect to outlook.office365.com:993 timed out")

            with patch("mail_receiver.web.fetch_messages", side_effect=fake_fetch):
                data = fetch_data(
                    {
                        "account_text": "user@outlook.com----secret----client----refresh-token",
                        "limit": 5,
                    },
                    config,
                )

            row = data["rows"][0]
            self.assertEqual(data["failed"], 1)
            self.assertEqual(row["stage"], "connect")
            self.assertEqual(row["timings"]["connect_ms"], 8001)
            self.assertEqual(row["raw_bytes"], 0)
            self.assertEqual(row["message_count"], 0)

    def test_otp_data_trims_response_to_xdauv_shape(self) -> None:
        with TemporaryDirectory() as directory:
            account_file = Path(directory) / "accounts.txt"
            account_file.write_text(
                "user@outlook.com----secret----client----refresh-token\n",
                encoding="utf-8",
            )
            config = WebConfig(account_file=account_file)

            result = web.otp_data({"mock": True, "limit": 1}, config)

        self.assertEqual(set(result.keys()), {"rows", "messages"})
        self.assertEqual(
            set(result["rows"][0].keys()), {"email", "ok", "stage", "error"}
        )
        self.assertTrue(result["rows"][0]["ok"])
        self.assertEqual(
            set(result["messages"][0].keys()), {"subject", "body_preview", "sent_at"}
        )

    def test_otp_data_defaults_filter_recipient_false_and_limit_50(self) -> None:
        seen_kwargs = {}

        def fake_fetch(_account, **kwargs):
            seen_kwargs.update(kwargs)
            return []

        with patch("mail_receiver.web.fetch_messages", side_effect=fake_fetch):
            web.otp_data(
                {"account_text": "user@outlook.com----secret----client----refresh-token"},
                WebConfig(),
            )

        self.assertIs(seen_kwargs["filter_recipient"], False)
        self.assertEqual(seen_kwargs["limit"], 50)

    def test_otp_route_is_registered_over_http(self) -> None:
        response = self.request_json(
            "POST",
            "/api/otp",
            body=json.dumps(
                {
                    "account_text": "user@outlook.com----secret----client----refresh-token",
                    "mock": True,
                }
            ).encode("utf-8"),
        )

        self.assertEqual(response[0], 200)
        self.assertIn("rows", response[2])
        self.assertIn("messages", response[2])


if __name__ == "__main__":
    unittest.main()
