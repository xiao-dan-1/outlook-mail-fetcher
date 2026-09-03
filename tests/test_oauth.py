"""oauth.get_cached_access_token 进程内缓存测试。"""
from __future__ import annotations

from io import BytesIO
import json
import unittest
import threading
import urllib.error
import urllib.parse
from unittest.mock import patch

from mail_receiver.accounts import Account
from mail_receiver import oauth
from mail_receiver.oauth import OAuthError


def _account(refresh_token: str = "refresh-token") -> Account:
    return Account(
        email="user@outlook.com",
        client_id="client-id",
        refresh_token=refresh_token,
        source_line=1,
    )


class OAuthTokenCacheTests(unittest.TestCase):
    def test_oauth_error_has_stable_stage(self) -> None:
        self.assertEqual(OAuthError("token failed").stage, "oauth")

    def setUp(self) -> None:
        oauth.clear_token_cache()

    def tearDown(self) -> None:
        oauth.clear_token_cache()

    def test_cached_token_is_reused_within_ttl(self) -> None:
        calls: list[int] = []

        def fake_refresh(_account, **_kwargs):
            calls.append(1)
            return oauth.OAuthToken(access_token="tok-1", expires_in=3600, scope="scope")

        with patch("mail_receiver.oauth.refresh_access_token", side_effect=fake_refresh):
            first = oauth.get_cached_access_token(_account())
            second = oauth.get_cached_access_token(_account())

        self.assertEqual(first.access_token, "tok-1")
        self.assertEqual(second.access_token, "tok-1")
        self.assertEqual(len(calls), 1)  # 第二次命中缓存，不再 refresh

    def test_cache_key_is_a_secret_free_digest(self) -> None:
        key = oauth._token_cache_key(_account(), "scope")
        self.assertNotIn("refresh-token", key)
        self.assertNotIn("client-id", key)
        self.assertNotIn("scope", key)
        self.assertNotIn(oauth.TOKEN_ENDPOINT, key)
        self.assertNotEqual(key, oauth._token_cache_key(_account(), "scope", "https://other"))

    def test_cache_key_uses_unambiguous_field_encoding(self) -> None:
        first = _account("a")
        second = _account("a,b")
        self.assertNotEqual(
            oauth._token_cache_key(first, "b,c"),
            oauth._token_cache_key(second, "c"),
        )

    def test_http_error_keeps_safe_provider_details_only(self) -> None:
        secret = "secret+/=token"
        body = json.dumps({
            "error": "invalid_grant",
            "error_description": (
                "AADSTS70000 " + secret + " "
                + urllib.parse.quote(secret) + " "
                + urllib.parse.quote_plus(secret)
            ),
            "extra": "do not show",
        }).encode()
        error = urllib.error.HTTPError(
            oauth.TOKEN_ENDPOINT, 400, "Bad Request", {}, BytesIO(body)
        )
        with patch("mail_receiver.oauth.urllib.request.urlopen", side_effect=error):
            with self.assertRaises(oauth.OAuthError) as raised:
                oauth.refresh_access_token(_account(secret))
        message = str(raised.exception)
        self.assertIn("HTTP 400", message)
        self.assertIn("AADSTS70000", message)
        self.assertNotIn(secret, message)
        self.assertNotIn(urllib.parse.quote(secret), message)
        self.assertNotIn(urllib.parse.quote_plus(secret), message)
        self.assertIn("[redacted]", message)
        self.assertLessEqual(len(message), 512)

    def test_invalid_token_responses_use_fixed_errors(self) -> None:
        for response, expected in (
            (b"not-json", "invalid JSON"),
            (b"[]", "non-object"),
            (b"{}", "valid access_token"),
            (b'{"access_token": 1}', "valid access_token"),
        ):
            class Response:
                def __enter__(self):
                    return self

                def __exit__(self, *_args):
                    return False

                def read(self):
                    return response

            with patch("mail_receiver.oauth.urllib.request.urlopen", return_value=Response()):
                with self.assertRaisesRegex(oauth.OAuthError, expected):
                    oauth.refresh_access_token(_account())

    def test_network_reason_is_trimmed_and_redacted(self) -> None:
        reason = " refresh-token\n leaked\t" + ("x" * 600)
        with patch(
            "mail_receiver.oauth.urllib.request.urlopen",
            side_effect=urllib.error.URLError(reason),
        ):
            with self.assertRaises(oauth.OAuthError) as raised:
                oauth.refresh_access_token(_account())
        self.assertNotIn("refresh-token", str(raised.exception))
        self.assertLessEqual(len(str(raised.exception)), 512)

    def test_expired_token_triggers_refresh(self) -> None:
        calls: list[int] = []

        def fake_refresh(_account, **_kwargs):
            calls.append(1)
            return oauth.OAuthToken(
                access_token=f"tok-{len(calls)}", expires_in=3600, scope="scope"
            )

        with patch("mail_receiver.oauth.refresh_access_token", side_effect=fake_refresh):
            first = oauth.get_cached_access_token(_account())

        # 模拟 token 过期：把缓存 entry 的 expiry 改成过去
        key = next(iter(oauth._token_cache))
        _expiry, token = oauth._token_cache[key]
        oauth._token_cache[key] = (0.0, token)

        with patch("mail_receiver.oauth.refresh_access_token", side_effect=fake_refresh):
            second = oauth.get_cached_access_token(_account())

        self.assertEqual(first.access_token, "tok-1")
        self.assertEqual(second.access_token, "tok-2")  # 过期后重新刷新
        self.assertEqual(len(calls), 2)

    def test_concurrent_cache_misses_share_one_refresh(self) -> None:
        calls: list[int] = []
        refresh_started = threading.Event()
        release_refresh = threading.Event()
        results: list[str] = []

        def fake_refresh(_account, **_kwargs):
            calls.append(1)
            refresh_started.set()
            self.assertTrue(release_refresh.wait(timeout=2))
            return oauth.OAuthToken(access_token="shared", expires_in=3600)

        def read_token() -> None:
            results.append(oauth.get_cached_access_token(_account()).access_token)

        with patch("mail_receiver.oauth.refresh_access_token", side_effect=fake_refresh):
            first = threading.Thread(target=read_token)
            second = threading.Thread(target=read_token)
            first.start()
            self.assertTrue(refresh_started.wait(timeout=2))
            second.start()
            release_refresh.set()
            first.join(timeout=2)
            second.join(timeout=2)

        self.assertEqual(calls, [1])
        self.assertEqual(results, ["shared", "shared"])


if __name__ == "__main__":
    unittest.main()
